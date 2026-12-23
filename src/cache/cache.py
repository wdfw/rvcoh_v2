"""Blocking write-back cache with event-driven fills and dirty evictions."""

from collections.abc import Generator
from weakref import WeakMethod

from src.bus.bus import Bus
from src.cache.replacement_policy import (
    LRUReplacementPolicy,
    RandomReplacementPolicy,
    ReplacementPolicy,
)
from src.config import DISPLAY_CONFIG
from src.config.cache import CacheConfig
from src.config.system import DEFAULT_RANDOM_SEED
from src.core.atomic import AtomicOperation
from src.core.cache import CacheLine, CacheStatus, MissStatus
from src.core.data_encoding import encode_write_data
from src.core.event import Event, EventComponent, EventOperation
from src.core.memory_port import MemoryPort


class Cache(MemoryPort):
    """Blocking write-back/write-allocate cache without inter-cache coherence."""

    _line_type = CacheLine

    def __init__(
        self,
        config: CacheConfig,
        bus: Bus,
        *,
        hart_id: int = 0,
        replacement_policy: ReplacementPolicy | None = None,
    ):
        config.validate()
        self.config = config
        self.bus = bus
        self.hart_id = hart_id
        self._change_observer = None
        if replacement_policy is not None:
            self.replacement_policy = replacement_policy
        elif config.replacement == "LRU":
            self.replacement_policy = LRUReplacementPolicy()
        else:
            self.replacement_policy = RandomReplacementPolicy(DEFAULT_RANDOM_SEED + hart_id)
        self._validate_memory()
        self.reset()

    def reset(self) -> None:
        """Discard all lines and reset victim choices; the owner cancels pending tasks."""
        self.status = CacheStatus.IDLE
        self.sets = [
            [
                self._line_type(bytearray(self.config.line_size_bytes))
                for _ in range(self.config.associativity)
            ]
            for _ in range(self.config.num_sets)
        ]
        self.replacement_policy.reset()

    def set_change_observer(self, observer) -> None:
        """Weakly attach a bound observer without keeping a discarded UI alive."""
        self._change_observer = WeakMethod(observer) if observer is not None else None

    def before_line_update(self, line) -> None:
        """Capture a preimage only when an observer is present; adds no simulated delay."""
        if self._change_observer is not None:
            observer = self._change_observer()
            if observer is not None:
                observer(line)

    def lookup_line(self, address: int) -> CacheLine:
        """Return the matching line or a detached miss line; never select a victim."""
        tag, set_index, _ = self.decode_address(address)
        for line in self.sets[set_index]:
            if line.valid and line.tag == tag:
                line.miss_state = MissStatus.NO_MISS
                return line
        return self._line_type(bytearray(), tag=tag, miss_state=MissStatus.UNCLASSIFIED)

    def request_read(
        self, address: int, size: int, *, read_byte: bool = False
    ) -> Generator[Event, None, int | bytes]:
        """Wait for lookup and any fill, then return the addressed bytes or integer."""
        self._validate_access(address, size)
        line = yield from self.access_line(address, "read")
        _, _, block_offset = self.decode_address(address)
        data = bytes(line.data[block_offset : block_offset + size])
        return data if read_byte else int.from_bytes(data, "little")

    def request_write(
        self, address: int, value: int | bytes, size: int, *, write_byte: bool = False
    ) -> Generator[Event, None, None]:
        """Allocate on a miss and commit only to the cache, marking the line dirty."""
        self._validate_access(address, size)
        data = encode_write_data(value, size, write_byte=write_byte)
        line = yield from self.access_line(address, "write")
        _, _, block_offset = self.decode_address(address)
        self.before_line_update(line)
        line.data[block_offset : block_offset + size] = data
        self.mark_dirty(line)
        self.bus.invalidate_reservations(address, size)

    def request_atomic(
        self, address: int, operation: AtomicOperation, value: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Write back and invalidate this cache's copy, then perform the AMO in DMEM."""
        yield from self._prepare_atomic(address, size, "atomic")
        return (yield from self.bus.request_atomic(address, operation, value, size))

    def request_load_reserved(
        self, address: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        yield from self._prepare_atomic(address, size, "lr")
        return (yield from self.bus.request_load_reserved(address, hart_id, size))

    def request_store_conditional(
        self, address: int, value: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        try:
            yield from self._prepare_atomic(address, size, "sc")
            return (yield from self.bus.request_store_conditional(address, value, hart_id, size))
        finally:
            self.clear_reservation(hart_id)

    def clear_reservation(self, hart_id: int) -> None:
        self.bus.clear_reservation(hart_id)

    def flush(self) -> Generator[Event, None, None]:
        """Write back all dirty lines, retaining clean valid copies."""
        for set_index, lines in enumerate(self.sets):
            for line in lines:
                if line.valid and line.dirty:
                    yield from self.write_back_line(set_index, line)

    def peek(self, address: int, size: int, *, read_byte: bool = False) -> int | bytes:
        """Inspect this cache's latest bytes, using DMEM for absent lines, without fills."""
        self._validate_range(address, size)
        data = bytearray()
        while len(data) < size:
            current = address + len(data)
            _, _, block_offset = self.decode_address(current)
            count = min(size - len(data), self.config.line_size_bytes - block_offset)
            line = self.lookup_line(current)
            if line.is_miss():
                data.extend(self.bus.peek(current, count, read_byte=True))
            else:
                data.extend(line.data[block_offset : block_offset + count])
        return bytes(data) if read_byte else int.from_bytes(data, "little")

    def access_line(self, address: int, operation: str) -> Generator[Event, None, CacheLine]:
        try:
            yield self._lookup_event(address, operation)
            line = self.lookup_line(address)
            self._set_access_status(line, operation)
            _, set_index, _ = self.decode_address(address)
            victim_line = line if line.is_hit() else self.select_victim_line(set_index)
            line = yield from self.resolve_access(address, operation, set_index, victim_line)
            way = next(i for i, candidate in enumerate(self.sets[set_index]) if candidate is line)
            self.replacement_policy.touch(set_index, way)
            return line
        finally:
            self.status = CacheStatus.IDLE

    def decode_address(self, address: int) -> tuple[int, int, int]:
        block_number, block_offset = divmod(address, self.config.line_size_bytes)
        tag, set_index = divmod(block_number, self.config.num_sets)
        return tag, set_index, block_offset

    def write_back_line(self, set_index: int, line: CacheLine) -> Generator[Event, None, None]:
        address = self.block_address(set_index, line)
        yield from self.bus.request_write(
            address, bytes(line.data), self.config.line_size_bytes, write_byte=True
        )
        self.mark_clean(line)

    def mark_dirty(self, line: CacheLine) -> None:
        self.before_line_update(line)
        line.dirty = True

    def mark_clean(self, line: CacheLine) -> None:
        self.before_line_update(line)
        line.dirty = False

    def block_address(self, set_index: int, line: CacheLine) -> int:
        return (line.tag * self.config.num_sets + set_index) * self.config.line_size_bytes

    def resolve_access(
        self, address: int, operation: str, set_index: int, victim_line: CacheLine
    ) -> Generator[Event, None, CacheLine]:
        line = self.lookup_line(address)
        self._set_access_status(line, operation)
        if line.is_hit():
            return line
        if victim_line.dirty:
            yield from self.write_back_line(set_index, victim_line)
        tag, _, block_offset = self.decode_address(address)
        data = yield from self.bus.request_read(
            address - block_offset, self.config.line_size_bytes, read_byte=True
        )
        self.before_line_update(victim_line)
        victim_line.data[:] = data
        victim_line.tag = tag
        victim_line.valid = True
        victim_line.dirty = False
        victim_line.miss_state = MissStatus.UNCLASSIFIED
        return victim_line

    def select_victim_line(self, set_index: int) -> CacheLine:
        lines = self.sets[set_index]
        for line in lines:
            if not line.valid:
                return line
        return lines[self.replacement_policy.choose_victim(len(lines), set_index=set_index)]

    def _prepare_atomic(
        self, address: int, size: int, operation: str
    ) -> Generator[Event, None, None]:
        self._validate_access(address, size)
        yield self._lookup_event(address, operation)
        line = self.lookup_line(address)
        if line.is_hit():
            _, set_index, _ = self.decode_address(address)
            if line.dirty:
                yield from self.write_back_line(set_index, line)
            self.before_line_update(line)
            line.valid = False
            line.miss_state = MissStatus.UNCLASSIFIED

    def _lookup_event(self, address: int, operation: str) -> Event:
        line = self.lookup_line(address)
        self._set_access_status(line, operation)
        outcome = "hit" if line.is_hit() else "miss"
        return Event(
            self.config.lookup_latency,
            f"Cache {operation} {outcome} {DISPLAY_CONFIG.format_address(address)}",
            component=EventComponent.CACHE,
            operation=EventOperation(operation),
            address=address,
        )

    def _set_access_status(self, line: CacheLine, operation: str) -> None:
        if operation not in ("read", "write"):
            self.status = CacheStatus.IDLE  # AMO／LR／SC bypass，不視為 Cache miss
        else:
            self.status = CacheStatus.HIT if line.is_hit() else CacheStatus.MISS

    def _validate_memory(self) -> None:
        memory = self.bus.dmem
        base = memory.end_address - len(memory)
        _, _, block_offset = self.decode_address(base)
        if block_offset or len(memory) % self.config.line_size_bytes:
            raise ValueError("DMEM base and size must align to cache.line_size_bytes")

    def _validate_access(self, address: int, size: int) -> None:
        self._validate_range(address, size)
        _, _, block_offset = self.decode_address(address)
        if block_offset + size > self.config.line_size_bytes:
            raise ValueError("cache request must stay within one line")

    def _validate_range(self, address: int, size: int) -> None:
        memory = self.bus.dmem
        base = memory.end_address - len(memory)
        if size < 1:
            raise ValueError("memory access size must be positive")
        if not base <= address < address + size <= memory.end_address:
            raise IndexError(f"cache access out of range: {DISPLAY_CONFIG.format_address(address)}")
