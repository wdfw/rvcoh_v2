"""Timing information yielded by a component while its execution is suspended."""

from collections.abc import Generator
from dataclasses import dataclass, field
from enum import Enum


class EventComponent(Enum):
    CPU = "cpu"  # 執行指令的 Hart
    CACHE = "cache"  # private Cache 或 CoherentCache
    BUS = "bus"  # Bus 傳輸與 coherence 仲裁
    MEMORY = "memory"  # IMEM／DMEM 存取
    CONSOLE = "console"  # Per-Hart host input


class EventOperation(Enum):
    EXECUTE = "execute"  # 執行指令
    READ = "read"  # 讀取資料
    WRITE = "write"  # 寫入資料
    ATOMIC = "atomic"  # atomic read-modify-write
    WAIT = "wait"  # 等待資源使用權，不是傳輸延遲
    LOAD_RESERVED = "lr"  # 讀取並建立 reservation
    STORE_CONDITIONAL = "sc"  # 檢查 reservation 並嘗試寫入
    BUS_READ = "BusRd"  # 取得可讀的 cache line
    BUS_READ_EXCLUSIVE = "BusRdX"  # 取得 cache line 與獨占寫入權
    BUS_UPGRADE = "BusUpgr"  # 只取得獨占寫入權


@dataclass
class Event:
    """Describe a wait and record its actual start and completion cycles."""

    required_cycles: int  # cycles needed before completion
    message: str = ""  # event description
    component: EventComponent | None = field(default=None, kw_only=True)  # 發出 Event 的元件
    operation: EventOperation | None = field(default=None, kw_only=True)  # 此階段的操作
    address: int | None = field(default=None, kw_only=True)  # 存取位址；EXECUTE 時為 PC
    size: int | None = field(default=None, kw_only=True)  # Memory request range in bytes
    writer_hart_id: int | None = field(default=None, kw_only=True)  # Peer writeback data owner
    start_cycle: int | None = field(default=None, init=False)  # actual start cycle
    completed_cycle: int | None = field(default=None, init=False)  # actual completion cycle

    def start(self, cycle: int) -> None:
        """Record when the system starts this event."""
        self.start_cycle = cycle

    def done(self, cycle: int) -> bool:
        """Return whether the wait is complete, recording its first completion."""
        if self.completed_cycle is not None:
            return True
        if self.start_cycle is None or cycle < self.start_cycle + self.required_cycles:
            return False
        self.completed_cycle = cycle
        return True


@dataclass
class Transication:
    """Keep every event yielded by one Hart task, in generation order."""

    hart_id: int  # 發起 task 的 Hart
    task: Generator[Event, None, object]  # 產生 Event 的 generator
    events: list[Event] = field(default_factory=list, init=False)  # 此 task 已產生的全部 Event
    _done: bool = field(default=False, init=False)  # generator 已正常執行結束

    def __iter__(self) -> "Transication":
        return self

    def __next__(self) -> Event:
        try:
            event = next(self.task)
        except StopIteration:
            self._done = True
            raise
        self.events.append(event)
        return event

    def done(self) -> bool:
        """Report normal task completion, not merely completion of its last event."""
        return self._done

    def close(self) -> None:
        """Cancel the task, releasing its locks while retaining recorded events."""
        self.task.close()
