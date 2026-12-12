"""Display settings for event records and diagnostic messages."""

from dataclasses import dataclass

DEFAULT_ADDRESS_FORMAT = "08x"  # zero-padded lowercase hexadecimal addresses


@dataclass
class DisplayConfig:
    """Formatting settings that do not change simulated hardware behavior."""

    address_format: str = DEFAULT_ADDRESS_FORMAT

    def format_address(self, address: int) -> str:
        """Format an address consistently in records and diagnostics."""
        return f"0x{address:{self.address_format}}"

    def validate(self) -> None:
        if not isinstance(self.address_format, str):
            raise TypeError("display.address_format must be a string")
        format(0, self.address_format)


DISPLAY_CONFIG = DisplayConfig()
