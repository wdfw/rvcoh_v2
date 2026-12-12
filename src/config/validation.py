"""Shared checks for externally supplied configuration values."""

from src.config.hart import WORD_MASK


def require_int(name: str, value: int, minimum: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


def validate_memory(name: str, base_address: int, size: int) -> None:
    require_int(f"{name}.base_address", base_address, 0)
    require_int(f"{name}.size", size, 1)
    if size & (size - 1):
        raise ValueError(f"{name}.size must be a power of two")
    if base_address + size > WORD_MASK + 1:
        raise ValueError(f"{name} must fit within the RV32 address space")
