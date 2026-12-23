"""Separate instruction and data memories with event-based data access."""

from collections.abc import Generator
from contextlib import contextmanager

from src.config import DISPLAY_CONFIG
from src.config.memory import DEFAULT_DMEM_BASE as DMEM_BASE
from src.config.memory import DEFAULT_IMEM_BASE as IMEM_BASE
from src.config.memory import (
    DEFAULT_MEMORY_LATENCY,
    MEMORY_RETRY_CYCLES,
    DmemConfig,
    ImemConfig,
)
from src.core.atomic import AtomicOperation, atomic_result
from src.core.data_encoding import encode_write_data
from src.core.event import Event, EventComponent, EventOperation
from src.core.memory_cell import MemoryCell
from src.core.memory_port import MemoryPort

__all__ = ["DMEM_BASE", "IMEM_BASE", "DataMemory", "InstructionMemory", "Memory"]


class Memory(MemoryPort):
    """Fixed-size byte storage addressed with absolute, little-endian accesses."""

    _event_name = "Memory"

    def __init__(
        self,
        base_address: int,
        size: int,
        *,
        read_latency: int = DEFAULT_MEMORY_LATENCY,
        write_latency: int = DEFAULT_MEMORY_LATENCY,
    ):
        self._base_address = base_address
        self._size = size
        self.read_latency = read_latency
        self.write_latency = write_latency
        self._changes: set[int] | None = None
        self.reset()

    def __len__(self) -> int:
        """Return the memory capacity in bytes."""
        return self._size

    @property
    def end_address(self) -> int:
        """Return the first address past the memory region."""
        return self._base_address + self._size

    def reset(self) -> None:
        """Zero storage immediately; the caller manages pending generators."""
        self._data: list[MemoryCell] = [MemoryCell() for _ in range(self._size)]
        self._reservations: dict[int, list[MemoryCell]] = {}  # Hart 的舊 reservation cells

    def peek(self, address: int, size: int, *, read_byte: bool = False) -> int | bytes:
        """Read stored data immediately without timing or access-state changes."""
        offset = self._offset(address, size)
        data = bytes(cell.data for cell in self._data[offset : offset + size])
        return data if read_byte else int.from_bytes(data, byteorder="little")

    def write(
        self, address: int, value: int | bytes, size: int, *, write_byte: bool = False
    ) -> None:
        """Store an integer's low bytes, or exactly size bytes in byte mode."""
        offset = self._offset(address, size)
        data = encode_write_data(value, size, write_byte=write_byte)
        for index, (cell, byte) in enumerate(
            zip(self._data[offset : offset + size], data, strict=False)
        ):
            if self._changes is not None and cell.data != byte:
                self._changes.add(address + index)
            cell.data = byte
            cell.state.reservations.clear()

    @contextmanager
    def track_changes(self):
        """Collect changed byte addresses only while a caller observes execution."""
        previous = self._changes
        changes = self._changes = set()
        try:
            yield changes
        finally:
            self._changes = previous
            if previous is not None:
                previous.update(changes)

    def request_read(
        self, address: int, size: int, *, read_byte: bool = False
    ) -> Generator[Event, None, int | bytes]:
        """Yield a wait, then return the completion-time value through yield from."""
        cells = yield from self._acquire_cells(address, size, exclusive=False)
        try:
            yield self._access_event("read", address, size)
            return self.peek(address, size, read_byte=read_byte)
        finally:
            self._release_cells(cells, exclusive=False)

    def request_write(
        self,
        address: int,
        value: int | bytes,
        size: int,
        *,
        write_byte: bool = False,
        writer_hart_id: int | None = None,
    ) -> Generator[Event, None, None]:
        """Yield a wait, then commit the store before returning to the caller."""
        cells = yield from self._acquire_cells(address, size, exclusive=False)
        try:
            event = self._access_event("write", address, size)
            event.writer_hart_id = writer_hart_id
            yield event
            self.write(address, value, size, write_byte=write_byte)
        finally:
            self._release_cells(cells, exclusive=False)

    def request_atomic(
        self, address: int, operation: AtomicOperation, value: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Hold the range through latency, then commit read-modify-write without yielding."""
        cells = yield from self._acquire_cells(address, size, exclusive=True)
        try:
            yield self._access_event("atomic", address, size)  # 嘗試搶占原子操作的位址
            old = self.peek(address, size)
            self.write(address, atomic_result(operation, old, value, size), size)
            return old
        finally:
            self._release_cells(cells, exclusive=True)

    def request_load_reserved(
        self, address: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Read and reserve together at completion; no lock remains between LR and SC."""
        self.clear_reservation(hart_id)
        cells = yield from self._acquire_cells(address, size, exclusive=False)
        try:
            yield self._access_event("lr", address, size)
            value = self.peek(address, size)
            for cell in cells:
                cell.state.reservations.add(hart_id)
            self._reservations[hart_id] = cells
            return value
        finally:
            self._release_cells(cells, exclusive=False)

    def request_store_conditional(
        self, address: int, value: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Check the reservation and commit without yielding while holding the byte locks."""
        try:
            cells = yield from self._acquire_cells(address, size, exclusive=True)
            try:
                yield self._access_event("sc", address, size)
                if not all(hart_id in cell.state.reservations for cell in cells):
                    return 1
                self.write(address, value, size)
                return 0
            finally:
                self._release_cells(cells, exclusive=True)
        finally:
            self.clear_reservation(hart_id)

    def clear_reservation(self, hart_id: int) -> None:
        for cell in self._reservations.pop(hart_id, ()):
            cell.state.reservations.discard(hart_id)

    def invalidate_reservations(self, address: int, size: int) -> None:
        """Notify byte-local reservations of a committed cache store."""
        offset = self._offset(address, size)
        for cell in self._data[offset : offset + size]:
            cell.state.reservations.clear()

    def _access_event(self, operation: str, address: int, size: int) -> Event:
        if operation == "atomic":
            latency = self.read_latency + self.write_latency
        elif operation in ("write", "sc"):
            # SC checks its reservation at completion, so failed attempts pay this too.
            latency = self.write_latency
        else:
            latency = self.read_latency
        return Event(
            required_cycles=latency,
            component=EventComponent.MEMORY,
            operation=EventOperation(operation),
            address=address,
            size=size,
            message=(
                f"{self._event_name} {operation} "
                f"{DISPLAY_CONFIG.format_address(address)}, size={size}"
            ),
        )

    def _acquire_cells(
        self, address: int, size: int, *, exclusive: bool
    ) -> Generator[Event, None, list[MemoryCell]]:
        offset = self._offset(address, size)
        cells = self._data[offset : offset + size]
        while any(
            cell.state.locked or (exclusive and cell.state.active_accesses) for cell in cells
        ):
            yield Event(
                MEMORY_RETRY_CYCLES,
                f"{self._event_name} wait for range "
                f"{DISPLAY_CONFIG.format_address(address)}, size={size}",
                component=EventComponent.MEMORY,
                operation=EventOperation.WAIT,
                address=address,
            )
        for cell in cells:
            if exclusive:
                cell.state.locked = True
            else:
                cell.state.active_accesses += 1
        return cells

    def _release_cells(self, cells: list[MemoryCell], *, exclusive: bool) -> None:
        for cell in cells:
            if exclusive:
                cell.state.locked = False
            else:
                cell.state.active_accesses -= 1

    def _offset(self, address: int, size: int) -> int:
        """Check the access boundary and translate an absolute address."""
        if size < 1:
            raise ValueError("memory access size must be positive")
        offset = address - self._base_address
        if offset < 0 or offset + size > self._size:
            raise IndexError(
                f"memory access out of range: {DISPLAY_CONFIG.format_address(address)}, size={size}"
            )
        return offset


class InstructionMemory(Memory):
    """Shared instruction storage; Hart fetch uses immediate peek()."""

    _event_name = "IMEM"

    def __init__(self, config: ImemConfig):
        self.config = config
        super().__init__(config.base_address, config.size)


class DataMemory(Memory):
    """Shared data storage using Memory's timed requests and byte locks."""

    _event_name = "DMEM"

    def __init__(self, config: DmemConfig):
        self.config = config
        super().__init__(
            config.base_address,
            config.size,
            read_latency=config.read_latency,
            write_latency=config.write_latency,
        )
