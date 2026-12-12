"""Common event-driven access interface for Cache, Bus and DataMemory."""

from abc import ABC, abstractmethod
from collections.abc import Generator

from src.core.atomic import AtomicOperation
from src.core.event import Event


class MemoryPort(ABC):
    """Require each memory port to define ordinary and atomic access methods."""

    @abstractmethod
    def request_read(
        self, address: int, size: int, *, read_byte: bool = False
    ) -> Generator[Event, None, int | bytes]:
        pass

    @abstractmethod
    def request_write(
        self,
        address: int,
        value: int | bytes,
        size: int,
        *,
        write_byte: bool = False,
    ) -> Generator[Event, None, None]:
        pass

    @abstractmethod
    def request_atomic(
        self, address: int, operation: AtomicOperation, value: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Read-modify-write a range exclusively against timed accesses; return its old value."""
        pass

    @abstractmethod
    def request_load_reserved(
        self, address: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Read data and replace this Hart's reservation."""
        pass

    @abstractmethod
    def request_store_conditional(
        self, address: int, value: int, hart_id: int, size: int = 4
    ) -> Generator[Event, None, int]:
        """Store only with a valid reservation; return zero on success, one on failure."""
        pass

    @abstractmethod
    def clear_reservation(self, hart_id: int) -> None:
        """Discard this Hart's reservation, including on reset."""
        pass

    @abstractmethod
    def peek(self, address: int, size: int, *, read_byte: bool = False) -> int | bytes:
        """Inspect the port's current data view without issuing a timed request."""
        pass
