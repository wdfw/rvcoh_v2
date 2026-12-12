"""Cache capacity, set geometry, lookup latency and random replacement seed."""

from dataclasses import dataclass

from src.config.validation import require_int

DEFAULT_CACHE_CAPACITY_BYTES = 1024  # Cache 資料容量，不含 metadata，單位為 bytes
DEFAULT_LINE_SIZE_BYTES = 16  # 每條 cache line 的資料大小，單位為 bytes
DEFAULT_ASSOCIATIVITY = 2  # 每個 set 的 way 數
DEFAULT_CACHE_LOOKUP_LATENCY = 0  # local access cycles beyond instruction execution
DEFAULT_CACHE_SNOOP_LATENCY = 0  # peer coherence lookup and state update cycles
DEFAULT_REPLACEMENT_SEED = 0  # reproducible random victim choices
DEFAULT_REPLACEMENT = "LRU"  # Cache 預設 replacement 策略


@dataclass(frozen=True)
class CacheConfig:
    """Set-associative write-back/write-allocate cache settings."""

    capacity_bytes: int = DEFAULT_CACHE_CAPACITY_BYTES
    line_size_bytes: int = DEFAULT_LINE_SIZE_BYTES
    associativity: int = DEFAULT_ASSOCIATIVITY
    lookup_latency: int = DEFAULT_CACHE_LOOKUP_LATENCY
    snoop_latency: int = DEFAULT_CACHE_SNOOP_LATENCY
    seed: int = DEFAULT_REPLACEMENT_SEED
    replacement: str = DEFAULT_REPLACEMENT

    @property
    def num_sets(self) -> int:
        return self.capacity_bytes // (self.line_size_bytes * self.associativity)

    def validate(self) -> None:
        for name, value, minimum in (
            ("capacity_bytes", self.capacity_bytes, 4),
            ("line_size_bytes", self.line_size_bytes, 4),
            ("associativity", self.associativity, 1),
        ):
            require_int(f"cache.{name}", value, minimum)
            if value & (value - 1):
                raise ValueError(f"cache.{name} must be a power of two")
        if self.capacity_bytes < self.line_size_bytes * self.associativity:
            raise ValueError("cache must contain at least one full set")
        require_int("cache.lookup_latency", self.lookup_latency, 0)
        require_int("cache.snoop_latency", self.snoop_latency, 0)
        require_int("cache.seed", self.seed, 0)
        if self.replacement not in ("RANDOM", "LRU"):
            raise ValueError("cache.replacement must be RANDOM or LRU")
