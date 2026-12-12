"""Independent RV32M arithmetic vectors, including division edge cases."""

import pytest

from src.cpu.alu import execute_alu

OPS = ("MUL", "MULH", "MULHSU", "MULHU", "DIV", "DIVU", "REM", "REMU")
MASK = 0xFFFFFFFF
# Expected unsigned results are listed in OPS order.
VECTORS = [
    (7, 3, (21, 0, 0, 0, 2, 2, 1, 1)),
    (-7, 3, (0xFFFFFFEB, MASK, MASK, 2, 0xFFFFFFFE, 0x55555553, MASK, 0)),
    (7, -3, (0xFFFFFFEB, MASK, 6, 6, 0xFFFFFFFE, 0, 1, 7)),
    (-7, -3, (21, 0, 0xFFFFFFF9, 0xFFFFFFF6, 2, 0, MASK, 0xFFFFFFF9)),
    (-0x80000000, -1, (0x80000000, 0, 0x80000000, 0x7FFFFFFF, 0x80000000, 0, 0, 0x80000000)),
    (-0x80000000, 2, (0, MASK, MASK, 1, 0xC0000000, 0x40000000, 0, 0)),
    (-1, -1, (1, 0, MASK, 0xFFFFFFFE, 1, 1, 0, 0)),
    (0x7FFFFFFF, 2, (0xFFFFFFFE, 0, 0, 0, 0x3FFFFFFF, 0x3FFFFFFF, 1, 1)),
    (0, 0, (0, 0, 0, 0, MASK, MASK, 0, 0)),
    (-1, 0, (0, 0, 0, 0, MASK, MASK, MASK, MASK)),
    (-0x80000000, 0, (0, 0, 0, 0, MASK, MASK, 0x80000000, 0x80000000)),
]


@pytest.mark.parametrize("index,op", list(enumerate(OPS)))
@pytest.mark.parametrize("left,right,expected", VECTORS)
def test_m_arithmetic_vectors(index, op, left, right, expected):
    value = execute_alu(op, left & MASK, right & MASK)
    assert value & MASK == expected[index]
