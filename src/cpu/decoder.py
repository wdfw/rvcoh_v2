"""Pure RV32IMA decoding without EBREAK; unsupported encodings raise ValueError."""

from src.config import DISPLAY_CONFIG
from src.config.hart import WORD_MASK
from src.core.instruction import FunctionFields, Instruction


def decode(word: int) -> Instruction:
    """Decode a word without reading registers, changing PC, or executing it."""
    if not 0 <= word <= WORD_MASK:
        raise ValueError("instruction word must be an unsigned 32-bit integer")
    opcode = _opacode(word)
    match opcode:
        case 0x37:  # LUI: upper immediate
            return _decode_U(word, "LUI")
        case 0x17:  # AUIPC: PC-relative upper immediate
            return _decode_U(word, "AUIPC")
        case 0x6F:  # JAL: PC-relative jump
            return _decode_J(word)
        case 0x67:  # JALR: register-indirect jump
            if _funct3(word) != 0:
                raise _unsupported(word)
            return _decode_I(word, "JALR")
        case 0x03:  # LOAD: data-memory read
            return _decode_I(word, _operation(word))
        case 0x13:  # OP-IMM: immediate arithmetic and shifts
            return _decode_immediate(word)
        case 0x23:  # STORE: data-memory write
            return _decode_S(word)
        case 0x63:  # BRANCH: conditional PC-relative branch
            return _decode_B(word)
        case 0x33:  # OP: register arithmetic, including the M extension
            return _decode_R(word)
        case 0x2F:  # AMO：32-bit AMO 與 LR／SC
            return _decode_atomic(word)
        case 0x0F:  # MISC-MEM: FENCE only
            return _decode_fence(word)
        case 0x73:  # SYSTEM: ECALL only, not execution or exit
            return _decode_system(word)
        case _:  # Unsupported opcode, including compressed instructions
            raise _unsupported(word)


def _decode_U(word: int, op: str) -> Instruction:
    """Decode the shifted, signed 32-bit upper immediate."""
    return Instruction(word, op, rd=_rd(word), imm=_signed(word & 0xFFFFF000, 32))


def _decode_I(word: int, op: str) -> Instruction:
    """Decode common destination, source, and signed 12-bit immediate fields."""
    return Instruction(word, op, rd=_rd(word), rs1=_rs1(word), imm=_signed(word >> 20, 12))


def _decode_immediate(word: int) -> Instruction:
    """Check shift upper bits; ordinary immediates use all twelve bits."""
    funct3 = _funct3(word)
    if funct3 in (1, 5):
        op = _operation(word)
        return Instruction(word, op, rd=_rd(word), rs1=_rs1(word), imm=(word >> 20) & 31)
    return _decode_I(word, _operation(word))


def _decode_R(word: int) -> Instruction:
    """Check funct3 and funct7 together before extracting register operands."""
    op = _operation(word)
    return Instruction(word, op, rd=_rd(word), rs1=_rs1(word), rs2=_rs2(word))


def _decode_S(word: int) -> Instruction:
    """Join the S-type immediate and preserve source register indices."""
    op = _operation(word)
    imm = ((word >> 25) << 5) | ((word >> 7) & 31)
    return Instruction(word, op, rs1=_rs1(word), rs2=_rs2(word), imm=_signed(imm, 12))


def _decode_B(word: int) -> Instruction:
    """Decode a signed byte offset, leaving target calculation to execute."""
    op = _operation(word)
    imm = (
        ((word >> 31) << 12)
        | (((word >> 7) & 1) << 11)
        | (((word >> 25) & 63) << 5)
        | (((word >> 8) & 15) << 1)
    )
    return Instruction(word, op, rs1=_rs1(word), rs2=_rs2(word), imm=_signed(imm, 13))


def _decode_J(word: int) -> Instruction:
    """Join the J-type immediate into a signed byte offset."""
    imm = (
        ((word >> 31) << 20)
        | (((word >> 12) & 255) << 12)
        | (((word >> 20) & 1) << 11)
        | (((word >> 21) & 1023) << 1)
    )
    return Instruction(word, "JAL", rd=_rd(word), imm=_signed(imm, 21))


def _decode_atomic(word: int) -> Instruction:
    """Decode word atomics and preserve ordering bits; LR requires rs2=0."""
    op = _operation(word)
    if op == "LR.W" and _rs2(word) != 0:
        raise _unsupported(word)
    return Instruction(
        word,
        op,
        rd=_rd(word),
        rs1=_rs1(word),
        rs2=None if op == "LR.W" else _rs2(word),
        aq=bool(word & (1 << 26)),
        rl=bool(word & (1 << 25)),
    )


def _decode_fence(word: int) -> Instruction:
    """Decode ordering masks; base FENCE ignores reserved rd and rs1 fields."""
    if _funct3(word) != 0:
        raise _unsupported(word)
    return Instruction(word, "FENCE", pred=(word >> 24) & 15, succ=(word >> 20) & 15, fm=word >> 28)


def _decode_system(word: int) -> Instruction:
    """Decode the ECALL system operation."""

    if _rd(word) != 0 or _rs1(word) != 0 or _funct3(word) != 0:
        raise _unsupported(word)

    imm = word >> 20
    if imm == 0:
        return Instruction(word, "ECALL")
    else:
        raise _unsupported(word)


def _opacode(word: int) -> int:
    """Extract the seven-bit opcode."""
    return word & 0x7F


def _rd(word: int) -> int:
    return (word >> 7) & 31


def _rs1(word: int) -> int:
    return (word >> 15) & 31


def _rs2(word: int) -> int:
    return (word >> 20) & 31


def _funct3(word: int) -> int:
    return (word >> 12) & 7


def _funct7(word: int) -> int:
    return (word >> 25) & 0x7F


def _funct5(word: int) -> int:
    return (word >> 27) & 31


def _signed(value: int, bits: int) -> int:
    sign = 1 << (bits - 1)
    return (value ^ sign) - sign


def _operation(word: int) -> str:
    """Select the operation by opcode and named function fields."""
    fields = FunctionFields(funct3=_funct3(word), funct7=_funct7(word), funct5=_funct5(word))
    match _opacode(word):
        case 0x03:  # LOAD
            return _load_operation(fields, word)
        case 0x23:  # STORE
            return _store_operation(fields, word)
        case 0x63:  # BRANCH
            return _branch_operation(fields, word)
        case 0x13:  # OP-IMM
            return _immediate_operation(fields, word)
        case 0x33:  # OP
            return _register_operation(fields, word)
        case 0x2F:  # AMO
            return _atomic_operation(fields, word)
    raise _unsupported(word)


# fmt: off
def _atomic_operation(field: FunctionFields, word: int) -> str:
    if field.funct3 != 2:
        raise _unsupported(word)
    if   field.funct5 == 0x02:
        return "LR.W"
    elif field.funct5 == 0x03:
        return "SC.W"
    elif field.funct5 == 0x01:
        return "AMOSWAP.W"
    elif field.funct5 == 0x00:
        return "AMOADD.W"
    elif field.funct5 == 0x04:
        return "AMOXOR.W"
    elif field.funct5 == 0x0C:
        return "AMOAND.W"
    elif field.funct5 == 0x08:
        return "AMOOR.W"
    elif field.funct5 == 0x10:
        return "AMOMIN.W"
    elif field.funct5 == 0x14:
        return "AMOMAX.W"
    elif field.funct5 == 0x18:
        return "AMOMINU.W"
    elif field.funct5 == 0x1C:
        return "AMOMAXU.W"
    else:
        raise _unsupported(word)


def _load_operation(field: FunctionFields, word: int) -> str:
    if   field.funct3 == 0:
        return "LB"
    elif field.funct3 == 1:
        return "LH"
    elif field.funct3 == 2:
        return "LW"
    elif field.funct3 == 4:
        return "LBU"
    elif field.funct3 == 5:
        return "LHU"
    else:
        raise _unsupported(word)


def _store_operation(field: FunctionFields, word: int) -> str:
    if   field.funct3 == 0:
        return "SB"
    elif field.funct3 == 1:
        return "SH"
    elif field.funct3 == 2:
        return "SW"
    else:
        raise _unsupported(word)


def _branch_operation(field: FunctionFields, word: int) -> str:
    if   field.funct3 == 0:
        return "BEQ"
    elif field.funct3 == 1:
        return "BNE"
    elif field.funct3 == 4:
        return "BLT"
    elif field.funct3 == 5:
        return "BGE"
    elif field.funct3 == 6:
        return "BLTU"
    elif field.funct3 == 7:
        return "BGEU"
    else:
        raise _unsupported(word)


def _immediate_operation(field: FunctionFields, word: int) -> str:
    if   field.funct3 == 0:
        return "ADDI"
    elif field.funct3 == 2:
        return "SLTI"
    elif field.funct3 == 3:
        return "SLTIU"
    elif field.funct3 == 4:
        return "XORI"
    elif field.funct3 == 6:
        return "ORI"
    elif field.funct3 == 7:
        return "ANDI"
    elif field.funct3 == 1 and field.funct7 == 0:
        return "SLLI"
    elif field.funct3 == 5 and field.funct7 == 0:
        return "SRLI"
    elif field.funct3 == 5 and field.funct7 == 0x20:
        return "SRAI"
    else:
        raise _unsupported(word)


def _register_operation(field: FunctionFields, word: int) -> str:
    if   field.funct3 == 0 and field.funct7 == 0:
        return "ADD"
    elif field.funct3 == 0 and field.funct7 == 0x20:
        return "SUB"
    elif field.funct3 == 1 and field.funct7 == 0:
        return "SLL"
    elif field.funct3 == 2 and field.funct7 == 0:
        return "SLT"
    elif field.funct3 == 3 and field.funct7 == 0:
        return "SLTU"
    elif field.funct3 == 4 and field.funct7 == 0:
        return "XOR"
    elif field.funct3 == 5 and field.funct7 == 0:
        return "SRL"
    elif field.funct3 == 5 and field.funct7 == 0x20:
        return "SRA"
    elif field.funct3 == 6 and field.funct7 == 0:
        return "OR"
    elif field.funct3 == 7 and field.funct7 == 0:
        return "AND"
    elif field.funct3 == 0 and field.funct7 == 1:
        return "MUL"
    elif field.funct3 == 1 and field.funct7 == 1:
        return "MULH"
    elif field.funct3 == 2 and field.funct7 == 1:
        return "MULHSU"
    elif field.funct3 == 3 and field.funct7 == 1:
        return "MULHU"
    elif field.funct3 == 4 and field.funct7 == 1:
        return "DIV"
    elif field.funct3 == 5 and field.funct7 == 1:
        return "DIVU"
    elif field.funct3 == 6 and field.funct7 == 1:
        return "REM"
    elif field.funct3 == 7 and field.funct7 == 1:
        return "REMU"
    else:
        raise _unsupported(word)


# fmt: on
def _unsupported(word: int) -> ValueError:
    return ValueError(f"unsupported or invalid instruction: {DISPLAY_CONFIG.format_address(word)}")
