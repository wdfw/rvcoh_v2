"""One byte of memory and its access state."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class MemoryCellState:
    """Reservations and in-flight access state for one byte."""

    reservations: set[int] = field(default_factory=set)  # 保留此 byte 的 Hart ID
    locked: bool = False  # atomic 是否獨占此 byte
    active_accesses: int = 0  # 尚未完成的一般讀寫數量


@dataclass(slots=True)
class MemoryCell:
    """Byte data with independent reservation and lock state."""

    data: int = 0  # 此 byte 的資料
    state: MemoryCellState = field(default_factory=MemoryCellState)  # 此 byte 的存取狀態
