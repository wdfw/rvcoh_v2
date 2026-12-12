"""Concurrent Hart-to-DMEM transfers with independent per-request delays."""

from collections.abc import Generator

from src.config import DISPLAY_CONFIG, BusConfig
from src.core.atomic import AtomicOperation
from src.core.event import Event, EventComponent, EventOperation
from src.core.memory_port import MemoryPort
from src.memory.memory import DataMemory


class Bus(MemoryPort):
    """Forward overlapping requests without arbitration or an in-flight limit."""

    def __init__(self, config: BusConfig, dmem: DataMemory):
        self.config = config
        self.dmem = dmem

    def request_read(
        self, address: int, size: int, *, read_byte: bool = False
    ) -> Generator[Event, None, int | bytes]:
        """Transfer the request, await DMEM, then transfer the response."""
        yield from self._transfer("read", address, size)
        data = yield from self.dmem.request_read(address, size, read_byte=read_byte)
        yield from self._transfer("read", address, size, response=True)
        return data

    def request_write(
        self,
        address: int,
        value: int | bytes,
        size: int,
        *,
        write_byte: bool = False,
    ) -> Generator[Event, None, None]:
        """Wait for request transfer, then await the completed DMEM store."""
        yield from self._transfer("write", address, size)
        yield from self.dmem.request_write(address, value, size, write_byte=write_byte)
        yield from self._transfer("write", address, size, response=True)

    def request_atomic(
        self, address: int, operation: AtomicOperation, value: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Wait for transfer, then let DMEM perform the atomic operation."""
        yield from self._transfer("atomic", address, size)
        result = yield from self.dmem.request_atomic(address, operation, value, size)
        yield from self._transfer("atomic", address, size, response=True)
        return result

    def request_load_reserved(
        self, address: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        yield from self._transfer("lr", address, size)
        result = yield from self.dmem.request_load_reserved(address, hart_id, size)
        yield from self._transfer("lr", address, size, response=True)
        return result

    def request_store_conditional(
        self, address: int, value: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        try:
            yield from self._transfer("sc", address, size)
            result = yield from self.dmem.request_store_conditional(address, value, hart_id, size)
            yield from self._transfer("sc", address, size, response=True)
            return result
        finally:
            self.clear_reservation(hart_id)

    def clear_reservation(self, hart_id: int) -> None:
        self.dmem.clear_reservation(hart_id)

    def invalidate_reservations(self, address: int, size: int) -> None:
        self.dmem.invalidate_reservations(address, size)

    def peek(self, address: int, size: int, *, read_byte: bool = False) -> int | bytes:
        """Read immediately for platform stdout and inspection, without events."""
        return self.dmem.peek(address, size, read_byte=read_byte)

    def _transfer(
        self, operation: str, address: int, size: int, *, response: bool = False
    ) -> Generator[Event, None, None]:
        """Fixed directional delay, independent of payload size and other requests."""
        cycles = self.config.response_latency if response else self.config.request_latency
        phase = "response" if response else "request"
        if cycles:
            yield Event(
                required_cycles=cycles,
                message=(
                    f"Bus {phase} {operation} "
                    f"{DISPLAY_CONFIG.format_address(address)}, size={size}"
                ),
                component=EventComponent.BUS,
                operation=EventOperation(operation),
                address=address,
            )
