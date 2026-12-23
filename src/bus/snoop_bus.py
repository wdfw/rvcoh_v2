"""Protocol-driven snooping bus; conflicting accesses wait on line reservations."""

from collections.abc import Generator
from typing import TYPE_CHECKING

from src.bus.bus import Bus
from src.cache.coherent_protocol import CoherentProtocol
from src.config import BusConfig
from src.core.atomic import AtomicOperation
from src.core.cache import BusTransaction, MissStatus, SnoopResponse
from src.core.event import Event, EventComponent, EventOperation
from src.memory.memory import DataMemory

if TYPE_CHECKING:
    from src.cache.coherent_cache import CoherentCache

RETRY_CYCLES = 1  # 每個 cycle 重試被其他 coherence 交易占用的 line


class SnoopBus(Bus):
    """Add cache registration, line reservations and coherence transactions to Bus."""

    def __init__(self, config: BusConfig, dmem: DataMemory, *, protocol: CoherentProtocol):
        super().__init__(config, dmem)
        self.protocol = protocol
        self.caches: list[CoherentCache] = []
        self.busy_lines: set[int] = set()

    def request_atomic(
        self, address: int, operation: AtomicOperation, value: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Hold affected lines through write-back, invalidation and the DMEM AMO."""
        request = self.dmem.request_atomic(address, operation, value, size)
        return (yield from self._request_exclusive(address, size, "atomic", request))

    def request_load_reserved(
        self, address: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        request = self.dmem.request_load_reserved(address, hart_id, size)
        return (yield from self._request_exclusive(address, size, "lr", request))

    def request_store_conditional(
        self, address: int, value: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        try:
            request = self.dmem.request_store_conditional(address, value, hart_id, size)
            return (yield from self._request_exclusive(address, size, "sc", request))
        finally:
            self.clear_reservation(hart_id)

    def connect_cache(self, cache: "CoherentCache") -> None:
        """Attach a snooping cache; all participants use the same line size."""
        if self.caches and cache.config.line_size_bytes != self.caches[0].config.line_size_bytes:
            raise ValueError("coherent caches must use the same line_size_bytes")
        self.caches.append(cache)

    def acquire_lines(self, addresses: set[int]) -> Generator[Event, None, None]:
        """Reserve target and victim together so eviction cannot deadlock."""
        while self.busy_lines & addresses:
            yield Event(
                RETRY_CYCLES,
                "Bus wait for cache line",
                component=EventComponent.BUS,
                operation=EventOperation.WAIT,
                address=min(self.busy_lines & addresses),
            )
        self.busy_lines.update(addresses)

    def release_lines(self, addresses: set[int]) -> None:
        self.busy_lines.difference_update(addresses)

    def request_line(
        self, requester: "CoherentCache", address: int, transaction: BusTransaction
    ) -> Generator[Event, None, SnoopResponse]:
        """Snoop peers after transfer; the caller holds the line reservation."""
        size = requester.config.line_size_bytes
        yield from self._transfer(transaction.value, address, size)
        peers = [cache for cache in self.caches if cache is not requester]
        yield from self._snoop_delay(peers, address, transaction.value)
        data = None
        shared = False
        for cache in peers:
            line = cache.lookup_line(address)
            if line.is_miss():
                continue
            shared = True
            state, write_back = self.protocol.snoop(line.coherence_state, transaction)
            if line.dirty:
                data = bytes(line.data)
            if write_back:
                yield from self.dmem.request_write(
                    address, data, size, write_byte=True, writer_hart_id=cache.hart_id
                )
            cache.before_line_update(line)
            line.coherence_state = state
        if transaction is BusTransaction.UPGRADE:
            yield from self._transfer(transaction.value, address, size, response=True)
            return SnoopResponse(None, shared)
        if data is None:
            data = yield from self.dmem.request_read(address, size, read_byte=True)
        yield from self._transfer(transaction.value, address, size, response=True)
        return SnoopResponse(data, shared)

    def _request_exclusive(
        self, address: int, size: int, operation: str, request: Generator[Event, None, int]
    ) -> Generator[Event, None, int]:
        addresses = set()
        if self.caches:
            cache = self.caches[0]
            cache._validate_range(address, size)
            _, _, offset = cache.decode_address(address)
            addresses = set(range(address - offset, address + size, cache.config.line_size_bytes))
        yield from self.acquire_lines(addresses)
        try:
            yield from self._transfer(operation, address, size)
            yield from self._invalidate_atomic_lines(addresses)
            result = yield from request
            yield from self._transfer(operation, address, size, response=True)
            return result
        finally:
            self.release_lines(addresses)

    def _invalidate_atomic_lines(self, addresses: set[int]) -> Generator[Event, None, None]:
        """Make DMEM authoritative, including MOESI's dirty owner, without filling a cache."""
        for address in sorted(addresses):
            yield from self._snoop_delay(self.caches, address, BusTransaction.READ_EXCLUSIVE.value)
            for cache in self.caches:
                line = cache.lookup_line(address)
                if line.is_miss():
                    continue
                if line.dirty:
                    yield from self.dmem.request_write(
                        address,
                        bytes(line.data),
                        cache.config.line_size_bytes,
                        write_byte=True,
                        writer_hart_id=cache.hart_id,
                    )
                cache.before_line_update(line)
                line.coherence_state, _ = self.protocol.snoop(
                    line.coherence_state, BusTransaction.READ_EXCLUSIVE
                )
                line.miss_state = MissStatus.UNCLASSIFIED

    def _snoop_delay(
        self, caches: list["CoherentCache"], address: int, operation: str
    ) -> Generator[Event, None, None]:
        """Broadcast in parallel, including misses; wait for the slowest participant.

        The caller holds the affected line reservations. State changes are applied
        after this barrier (and any required dirty writeback), before responding.
        Emit an event even when the delay is zero.
        """
        cycles = max((cache.config.snoop_latency for cache in caches), default=0)
        yield Event(
            cycles,
            f"Cache snoop {operation} 0x{address:08x}, peers={len(caches)}",
            component=EventComponent.CACHE,
            operation=EventOperation(operation),
            address=address,
        )
