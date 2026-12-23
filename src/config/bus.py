"""Concurrent bus request and response timing."""

from dataclasses import dataclass

from src.config.validation import require_int

DEFAULT_BUS_REQUEST_LATENCY = 1  # outbound request / control message cycles
DEFAULT_BUS_RESPONSE_LATENCY = 0  # returning data / completion acknowledgement cycles


@dataclass(frozen=True)
class BusConfig:
    """Independent outbound and return delays for every transaction."""

    request_latency: int = DEFAULT_BUS_REQUEST_LATENCY
    response_latency: int = DEFAULT_BUS_RESPONSE_LATENCY

    def validate(self) -> None:
        require_int("bus.request_latency", self.request_latency, 0)
        require_int("bus.response_latency", self.response_latency, 0)
