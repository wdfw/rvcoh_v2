"""The RV32 integer ALU, including the M multiply/divide unit."""

from src.config.hart import REGISTER_BITS as WORD_BITS
from src.config.hart import WORD_MASK

# fmt: off
M_OPS = {
    "MUL", "MULH", "MULHSU", "MULHU",  # 整數乘法
    "DIV", "DIVU",                    # 整數除法
    "REM", "REMU",                    # 整數餘數
}

ALU_OPS = {
    "ADD", "SUB", "ADDI",                          # 整數加減法
    "SLL", "SRL", "SRA", "SLLI", "SRLI", "SRAI",  # 位移運算
    "SLT", "SLTU", "SLTI", "SLTIU",                # 大小比較
    "XOR", "OR", "AND", "XORI", "ORI", "ANDI",      # 位元邏輯運算
    *M_OPS,                                      # M extension：整數乘除法與餘數
}
# fmt: on


def signed(value: int, bits: int = WORD_BITS) -> int:
    """Interpret an unsigned bit pattern as a signed integer."""
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def execute_alu(op: str, left: int, right: int) -> int:
    """Compute without side effects; Hart truncates the result on write-back."""
    match op:
        case "ADD" | "ADDI":
            return left + right
        case "SUB":
            return left - right
        case "SLL" | "SLLI":
            return left << (right & 31)
        case "SLT" | "SLTI":
            return int(signed(left) < signed(right))
        case "SLTU" | "SLTIU":
            return int(left < right)
        case "XOR" | "XORI":
            return left ^ right
        case "SRL" | "SRLI":
            return left >> (right & 31)
        case "SRA" | "SRAI":
            return signed(left) >> (right & 31)
        case "OR" | "ORI":
            return left | right
        case "AND" | "ANDI":
            return left & right
        case op if op in M_OPS:
            return _multiply_divide(op, left, right)
        case _:
            raise ValueError(f"unsupported ALU operation: {op}")


def _multiply_divide(op: str, left: int, right: int) -> int:
    """Use full-width products and integer-only division toward zero."""
    match op:
        case "MUL":
            return left * right
        case "MULH":
            return (signed(left) * signed(right)) >> WORD_BITS
        case "MULHSU":
            return (signed(left) * right) >> WORD_BITS
        case "MULHU":
            return (left * right) >> WORD_BITS
        case "DIV" | "REM":
            dividend, divisor = signed(left), signed(right)
        case "DIVU" | "REMU":
            dividend, divisor = left, right
    if divisor == 0:
        return left if op in {"REM", "REMU"} else WORD_MASK
    quotient = abs(dividend) // abs(divisor)
    if (dividend < 0) != (divisor < 0):
        quotient = -quotient
    return dividend - quotient * divisor if op in {"REM", "REMU"} else quotient
