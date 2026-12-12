"""Shared cache line data, access status and coherence information."""

from dataclasses import dataclass
from enum import Enum


class CacheStatus(Enum):
    IDLE = "idle"  # 沒有一般 Cache 存取正在處理
    HIT = "hit"  # 命中 Cache，且已有所需存取權限
    MISS = "miss"  # 等待 Cache 替換、dirty write-back 或 fill
    UPGRADE = "upgrade"  # 資料已在 Cache，等待取得寫入權限


class MissStatus(Enum):
    """No miss, or the classification of an observed cache miss."""

    NO_MISS = "no_miss"  # 沒有 miss，存取時表示 cache hit
    COLD = "cold"  # 此 cache 從未載入過該 line
    CAPACITY = "capacity"  # 容量不足，同容量的 fully associative LRU cache 也會 miss
    CONFLICT = "conflict"  # 參考 cache 仍有該 line，但實際 cache 已因映射或替換而失去
    COHERENCE = "coherence"  # 該 line 被其他 Hart 的 snoop invalidate，尚未重新載入
    UNCLASSIFIED = "unclassified"  # 已發生 miss，但尚未判定原因

    def is_miss(self) -> bool:
        return self is not MissStatus.NO_MISS

    def is_hit(self) -> bool:
        return not self.is_miss()


class CacheState(Enum):
    MODIFIED = "M"  # Modified：唯一有效副本，DMEM 可能仍是舊資料
    OWNED = "O"  # Owned：負責共享的 dirty 資料，DMEM 可能仍是舊資料
    EXCLUSIVE = "E"  # Exclusive：唯一有效副本，內容與 DMEM 一致
    SHARED = "S"  # Shared：共享唯讀副本；MOESI 有 O 時，DMEM 可仍是舊資料
    INVALID = "I"  # Invalid：此 line 無效


class BusTransaction(Enum):
    READ = "BusRd"  # 取得可讀的 shared 副本
    READ_EXCLUSIVE = "BusRdX"  # 取得資料與獨占寫入權
    UPGRADE = "BusUpgr"  # 已有 shared 資料，只取得獨占寫入權


@dataclass(frozen=True)
class SnoopResponse:
    """Data and peer-presence information returned by a coherent bus request."""

    data: bytes | None  # BusUpgr 不搬移資料，其餘交易回傳整條 line
    shared: bool  # snoop 時是否有其他 Cache 持有有效副本


@dataclass
class CacheLine:
    """One ordinary cache way's data, tag, validity and dirty bit."""

    data: bytearray
    tag: int = 0
    valid: bool = False
    dirty: bool = False
    miss_state: MissStatus = MissStatus.UNCLASSIFIED  # 最近查詢或存取的結果；初始 line 尚未載入

    def is_miss(self) -> bool:
        return self.miss_state.is_miss()

    def is_hit(self) -> bool:
        return self.miss_state.is_hit()


@dataclass
class CoherentCacheLine:
    """Store coherence state explicitly; valid and dirty are read-only views."""

    data: bytearray
    tag: int = 0
    coherence_state: CacheState = CacheState.INVALID
    miss_state: MissStatus = (
        MissStatus.UNCLASSIFIED
    )  # 最近查詢或存取的結果；與 coherence_state 獨立

    def is_miss(self) -> bool:
        return self.miss_state.is_miss()

    def is_hit(self) -> bool:
        return self.miss_state.is_hit()

    @property
    def valid(self) -> bool:
        return self.coherence_state is not CacheState.INVALID

    @property
    def dirty(self) -> bool:
        return self.coherence_state in (CacheState.MODIFIED, CacheState.OWNED)
