"""A Cache subclass that acquires protocol-specific permissions through SnoopBus."""

from collections.abc import Generator

from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_protocol import CoherentProtocol
from src.cache.replacement_policy import ReplacementPolicy
from src.config.cache import CacheConfig
from src.core.cache import BusTransaction, CacheState, CacheStatus, CoherentCacheLine
from src.core.event import Event


class CoherentCache(Cache):
    """Reuse cache storage and reads/writes; add snooping and line reservations."""

    _line_type = CoherentCacheLine

    def __init__(
        self,
        config: CacheConfig,
        bus: SnoopBus,
        *,
        protocol: CoherentProtocol,
        hart_id: int = 0,
        replacement_policy: ReplacementPolicy | None = None,
    ):
        super().__init__(config, bus, hart_id=hart_id, replacement_policy=replacement_policy)
        self.protocol = protocol
        self.bus.connect_cache(self)

    def flush(self) -> Generator[Event, None, None]:
        """Reserve and write back each dirty line, retaining clean valid copies."""
        for set_index, lines in enumerate(self.sets):
            for line in lines:
                if not line.valid or not line.dirty:
                    continue
                addresses = {self.block_address(set_index, line)}
                yield from self.bus.acquire_lines(addresses)
                try:
                    if line.dirty:
                        yield from self.write_back_line(set_index, line)
                finally:
                    self.bus.release_lines(addresses)

    def mark_dirty(self, line: CoherentCacheLine) -> None:
        self.before_line_update(line)
        line.coherence_state = CacheState.MODIFIED

    def mark_clean(self, line: CoherentCacheLine) -> None:
        # 寫回後保留 Shared；不額外探測是否可升為 Exclusive。
        self.before_line_update(line)
        line.coherence_state = CacheState.SHARED

    def resolve_access(
        self, address: int, operation: str, set_index: int, victim_line: CoherentCacheLine
    ) -> Generator[Event, None, CoherentCacheLine]:
        _, _, block_offset = self.decode_address(address)
        addresses = {address - block_offset}
        if victim_line.valid:
            addresses.add(self.block_address(set_index, victim_line))
        yield from self.bus.acquire_lines(addresses)
        try:
            return (yield from self._synchronize_line(address, operation, set_index, victim_line))
        finally:
            # 繼承的 read/write 接著完成，中間沒有 yield，不會被其他交易插入。
            self.bus.release_lines(addresses)

    def _set_access_status(self, line: CoherentCacheLine, operation: str) -> None:
        super()._set_access_status(line, operation)
        if operation in ("read", "write") and line.is_hit():
            transaction = self.protocol.cpu_transaction(line.coherence_state, operation)
            if transaction is BusTransaction.UPGRADE:
                self.status = CacheStatus.UPGRADE

    def _prepare_atomic(
        self, address: int, size: int, operation: str
    ) -> Generator[Event, None, None]:
        """SnoopBus synchronizes cached copies for AMO, LR and SC."""
        self._validate_access(address, size)
        yield self._lookup_event(address, operation)

    def _synchronize_line(
        self, address: int, operation: str, set_index: int, victim_line: CoherentCacheLine
    ) -> Generator[Event, None, CoherentCacheLine]:
        # 等待使用權期間可能被 invalidate，重新查詢當下的 coherence 狀態。
        line = self.lookup_line(address)
        transaction = self.protocol.cpu_transaction(line.coherence_state, operation)
        if line.is_miss():
            self.status = CacheStatus.MISS
        elif transaction is BusTransaction.UPGRADE:
            self.status = CacheStatus.UPGRADE
        else:
            self.status = CacheStatus.HIT
        if transaction is None:
            return line
        miss_state = line.miss_state
        if line.is_miss() and victim_line.dirty:
            yield from self.write_back_line(set_index, victim_line)
        tag, _, block_offset = self.decode_address(address)
        response = yield from self.bus.request_line(self, address - block_offset, transaction)
        self.before_line_update(victim_line)
        if response.data is not None:
            victim_line.data[:] = response.data
        victim_line.tag = tag
        victim_line.coherence_state = self.protocol.fill_state(transaction, shared=response.shared)
        victim_line.miss_state = miss_state
        return victim_line
