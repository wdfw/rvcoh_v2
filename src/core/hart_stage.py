"""Observable execution stages of a sequential Hart."""

from enum import Enum


class HartStage(Enum):
    IDLE = "idle"  # 尚未開始或已完成一條指令
    FETCH = "fetch"  # 從 IMEM 讀取指令
    DECODE = "decode"  # 解碼指令與 operands
    EXECUTE = "execute"  # 計算執行結果並等待指令 latency
    MEMORY_ACCESS = "memory_access"  # 透過 MemoryPort 存取資料
    WRITE_BACK = "write_back"  # 寫回 registers、PC 與執行結果
    EXITED = "exited"  # Hart 已結束執行
