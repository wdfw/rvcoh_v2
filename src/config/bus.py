"""Concurrent bus timing and a reserved arbitration seed."""

from dataclasses import dataclass

from src.config.validation import require_int

DEFAULT_BUS_REQUEST_LATENCY = 1  # outbound request / control message cycles
DEFAULT_BUS_RESPONSE_LATENCY = 0  # returning data / completion acknowledgement cycles
DEFAULT_BUS_SEED = 0  # 預留仲裁用 random seed，目前仲裁尚未使用亂數


@dataclass(frozen=True)
class BusConfig:
    """Independent outbound and return delays for every transaction."""

    request_latency: int = DEFAULT_BUS_REQUEST_LATENCY
    response_latency: int = DEFAULT_BUS_RESPONSE_LATENCY
    seed: int = DEFAULT_BUS_SEED

    def validate(self) -> None:
        require_int("bus.request_latency", self.request_latency, 0)
        require_int("bus.response_latency", self.response_latency, 0)
        require_int("bus.seed", self.seed, 0)
