"""Atomic read-modify-write operations, independent of storage and timing."""

from enum import Enum


class AtomicOperation(Enum):
    SWAP = "swap"  # 用來源值取代舊值
    ADD = "add"  # 相加，保留指定寬度的低位元
    XOR = "xor"  # bitwise XOR
    AND = "and"  # bitwise AND
    OR = "or"  # bitwise OR
    MIN = "min"  # signed 最小值
    MAX = "max"  # signed 最大值
    MINU = "minu"  # unsigned 最小值
    MAXU = "maxu"  # unsigned 最大值


def atomic_result(operation: AtomicOperation, old: int, value: int, size: int) -> int:
    """Return the new unsigned value, truncated to the access width."""
    mask = (1 << (size * 8)) - 1
    old, value = old & mask, value & mask
    sign = 1 << (size * 8 - 1)
    match operation:
        case AtomicOperation.SWAP:
            return value
        case AtomicOperation.ADD:
            return (old + value) & mask
        case AtomicOperation.XOR:
            return old ^ value
        case AtomicOperation.AND:
            return old & value
        case AtomicOperation.OR:
            return old | value
        case AtomicOperation.MIN:
            return old if (old ^ sign) < (value ^ sign) else value
        case AtomicOperation.MAX:
            return old if (old ^ sign) > (value ^ sign) else value
        case AtomicOperation.MINU:
            return min(old, value)
        case AtomicOperation.MAXU:
            return max(old, value)
        case _:
            raise ValueError(f"unsupported atomic operation: {operation}")
