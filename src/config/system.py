"""System-wide Hart count, cache mode, coherence protocol and execution limits."""

from dataclasses import dataclass

from src.config.hart import DEFAULT_NUM_CORES
from src.config.validation import require_int

DEFAULT_MAX_CYCLES = None  # no execution limit unless configured
MAX_NUM_CORES = 256  # maximum supported Hart count
DEFAULT_USE_CACHE = True  # 是否使用每個 Hart 的 private Cache
DEFAULT_PROTOCOL = "MSI"  # Cache coherence protocol
DEFAULT_RANDOM_SEED = 0  # Reproducible random choices across the system.


@dataclass(frozen=True)
class SystemConfig:
    """Settings shared by the simulated Harts and cycle driver."""

    num_cores: int = DEFAULT_NUM_CORES
    max_cycles: int | None = DEFAULT_MAX_CYCLES
    use_cache: bool = DEFAULT_USE_CACHE
    protocol: str = DEFAULT_PROTOCOL
    keeping_event: int | None = None  # Maximum completed raw events; None keeps all.
    seed: int = DEFAULT_RANDOM_SEED

    def validate(self) -> None:
        require_int("system.seed", self.seed, 0)
        require_int("system.num_cores", self.num_cores, 1)
        if self.num_cores > MAX_NUM_CORES:
            raise ValueError(f"system.num_cores must be at most {MAX_NUM_CORES}")
        if self.max_cycles is not None:
            require_int("system.max_cycles", self.max_cycles, 1)
        if self.keeping_event is not None:
            require_int("system.keeping_event", self.keeping_event, 0)
        if type(self.use_cache) is not bool:
            raise TypeError("system.use_cache must be a boolean")
        if not isinstance(self.protocol, str):
            raise TypeError("system.protocol must be a string")
        if self.protocol not in ("NONE", "MSI", "MESI", "MOESI"):
            raise ValueError(f"unsupported system.protocol: {self.protocol}")
