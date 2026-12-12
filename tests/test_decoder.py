"""Check RV32I instruction fields, immediate layouts and unsupported encodings."""

import pytest

from src.core.instruction import FunctionFields, Instruction
from src.cpu.decoder import decode

REGISTER_OPS = [
    (0, 1, "MUL"),
    (1, 1, "MULH"),
    (2, 1, "MULHSU"),
    (3, 1, "MULHU"),
    (4, 1, "DIV"),
    (5, 1, "DIVU"),
    (6, 1, "REM"),
    (7, 1, "REMU"),
    (0, 0, "ADD"),
    (0, 0x20, "SUB"),
    (1, 0, "SLL"),
    (2, 0, "SLT"),
    (3, 0, "SLTU"),
    (4, 0, "XOR"),
    (5, 0, "SRL"),
    (5, 0x20, "SRA"),
    (6, 0, "OR"),
    (7, 0, "AND"),
]
IMMEDIATE_OPS = [(0, "ADDI"), (2, "SLTI"), (3, "SLTIU"), (4, "XORI"), (6, "ORI"), (7, "ANDI")]
LOAD_OPS = [(0, "LB"), (1, "LH"), (2, "LW"), (4, "LBU"), (5, "LHU")]
BRANCH_OPS = [(0, "BEQ"), (1, "BNE"), (4, "BLT"), (5, "BGE"), (6, "BLTU"), (7, "BGEU")]


def test_function_fields_have_named_selectors():
    fields = FunctionFields(funct3=5, funct7=0x20, funct5=0x08)
    assert fields.funct3 == 5
    assert fields.funct7 == 0x20
    assert fields.funct5 == 0x08


def _i_word(opcode, funct3, imm, rd=31, rs1=17):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | opcode


def _s_word(funct3, imm, rs1=17, rs2=31):
    bits = imm & 0xFFF
    return (
        ((bits >> 5) << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | ((bits & 31) << 7) | 0x23
    )


def _b_word(funct3, imm, rs1=17, rs2=31):
    bits = imm & 0x1FFF
    return (
        (((bits >> 12) & 1) << 31)
        | (((bits >> 5) & 63) << 25)
        | (rs2 << 20)
        | (rs1 << 15)
        | (funct3 << 12)
        | (((bits >> 1) & 15) << 8)
        | (((bits >> 11) & 1) << 7)
        | 0x63
    )


def _j_word(imm, rd=31):
    bits = imm & 0x1F_FFFF
    return (
        (((bits >> 20) & 1) << 31)
        | (((bits >> 1) & 1023) << 21)
        | (((bits >> 11) & 1) << 20)
        | (((bits >> 12) & 255) << 12)
        | (rd << 7)
        | 0x6F
    )


@pytest.mark.parametrize(("funct3", "funct7", "op"), REGISTER_OPS)
@pytest.mark.parametrize(("rd", "rs1", "rs2"), [(0, 31, 17), (31, 0, 1)])
def test_register_operations(funct3, funct7, op, rd, rs1, rs2):
    word = (funct7 << 25) | (rs2 << 20) | (rs1 << 15) | (funct3 << 12) | (rd << 7) | 0x33
    assert decode(word) == Instruction(word, op, rd=rd, rs1=rs1, rs2=rs2)


@pytest.mark.parametrize(("funct3", "op"), IMMEDIATE_OPS)
@pytest.mark.parametrize("imm", [-2048, -1, 0, 1, 2047])
def test_immediate_operations(funct3, op, imm):
    word = _i_word(0x13, funct3, imm)
    assert decode(word) == Instruction(word, op, rd=31, rs1=17, imm=imm)


@pytest.mark.parametrize(
    ("funct3", "funct7", "op"), [(1, 0, "SLLI"), (5, 0, "SRLI"), (5, 32, "SRAI")]
)
@pytest.mark.parametrize("shamt", [0, 1, 31])
def test_shift_immediates(funct3, funct7, op, shamt):
    word = _i_word(0x13, funct3, (funct7 << 5) | shamt)
    assert decode(word) == Instruction(word, op, rd=31, rs1=17, imm=shamt)


@pytest.mark.parametrize(("funct3", "op"), LOAD_OPS)
@pytest.mark.parametrize("imm", [-2048, -1, 0, 2047])
def test_loads(funct3, op, imm):
    word = _i_word(0x03, funct3, imm)
    assert decode(word) == Instruction(word, op, rd=31, rs1=17, imm=imm)


@pytest.mark.parametrize(("funct3", "op"), [(0, "SB"), (1, "SH"), (2, "SW")])
@pytest.mark.parametrize("imm", [-2048, -1, 0, 31, 32, 2047])
def test_stores(funct3, op, imm):
    word = _s_word(funct3, imm)
    assert decode(word) == Instruction(word, op, rs1=17, rs2=31, imm=imm)


@pytest.mark.parametrize(("funct3", "op"), BRANCH_OPS)
@pytest.mark.parametrize("imm", [-4096, -2, 0, 2, 32, 2048, 4094])
def test_branches(funct3, op, imm):
    word = _b_word(funct3, imm)
    assert decode(word) == Instruction(word, op, rs1=17, rs2=31, imm=imm)


@pytest.mark.parametrize("imm", [-1048576, -2, 0, 2, 2048, 4096, 1048574])
def test_jal(imm):
    word = _j_word(imm)
    assert decode(word) == Instruction(word, "JAL", rd=31, imm=imm)


@pytest.mark.parametrize("imm", [-2048, -1, 0, 2047])
def test_jalr(imm):
    word = _i_word(0x67, 0, imm)
    assert decode(word) == Instruction(word, "JALR", rd=31, rs1=17, imm=imm)


@pytest.mark.parametrize(("opcode", "op"), [(0x37, "LUI"), (0x17, "AUIPC")])
@pytest.mark.parametrize(
    ("bits", "imm"), [(0, 0), (0x7FFFF, 0x7FFFF000), (0x80000, -2147483648), (0xFFFFF, -4096)]
)
def test_upper_immediates(opcode, op, bits, imm):
    word = (bits << 12) | (31 << 7) | opcode
    assert decode(word) == Instruction(word, op, rd=31, imm=imm)


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        (0x00000013, Instruction(0x00000013, "ADDI", rd=0, rs1=0, imm=0)),
        (0x00008067, Instruction(0x00008067, "JALR", rd=0, rs1=1, imm=0)),
        (0x02051C63, Instruction(0x02051C63, "BNE", rs1=10, rs2=0, imm=56)),
        (0x0047A783, Instruction(0x0047A783, "LW", rd=15, rs1=15, imm=4)),
        (0x00E7A023, Instruction(0x00E7A023, "SW", rs1=15, rs2=14, imm=0)),
        (0xFF450513, Instruction(0xFF450513, "ADDI", rd=10, rs1=10, imm=-12)),
        (0x00A03533, Instruction(0x00A03533, "SLTU", rd=10, rs1=0, rs2=10)),
        (0xFFDFF06F, Instruction(0xFFDFF06F, "JAL", rd=0, imm=-4)),
    ],
)
def test_known_words_and_pseudo_instructions(word, expected):
    assert decode(word) == expected


def test_ecall():
    assert decode(0x00000073) == Instruction(0x00000073, "ECALL")


def test_ebreak_is_unsupported():
    with pytest.raises(ValueError, match="unsupported or invalid instruction: 0x00100073"):
        decode(0x00100073)


@pytest.mark.parametrize("funct5", [2, 3])
@pytest.mark.parametrize("aqrl", range(4))
def test_lr_sc_decode(funct5, aqrl):
    word = (funct5 << 27) | (aqrl << 25) | 0x202F
    instruction = decode(word)
    assert instruction.op == ("LR.W" if funct5 == 2 else "SC.W")
    assert instruction.aq == bool(aqrl & 2)
    assert instruction.rl == bool(aqrl & 1)


def test_register_funct7_rejects_every_unimplemented_combination():
    supported = {(funct3, funct7) for funct3, funct7, _ in REGISTER_OPS}
    for funct7 in range(128):
        for funct3 in range(8):
            if (funct3, funct7) not in supported:
                word = (funct7 << 25) | (funct3 << 12) | 0x33
                with pytest.raises(ValueError, match=f"0x{word:08x}"):
                    decode(word)


@pytest.mark.parametrize(("funct3", "allowed"), [(1, {0}), (5, {0, 32})])
def test_shift_upper_bits_reject_reserved_and_rv64_encodings(funct3, allowed):
    for funct7 in range(128):
        if funct7 not in allowed:
            word = _i_word(0x13, funct3, funct7 << 5)
            with pytest.raises(ValueError, match=f"0x{word:08x}"):
                decode(word)


@pytest.mark.parametrize(
    ("opcode", "allowed"),
    [(0x03, {0, 1, 2, 4, 5}), (0x23, {0, 1, 2}), (0x63, {0, 1, 4, 5, 6, 7}), (0x67, {0})],
)
def test_invalid_funct3(opcode, allowed):
    for funct3 in range(8):
        if funct3 not in allowed:
            with pytest.raises(ValueError, match="unsupported or invalid"):
                decode((funct3 << 12) | opcode)


@pytest.mark.parametrize(
    "word",
    [
        0,
        0x00000001,
        0xFFFFFFFF,
        0x0000100F,
        0x000000F3,
        0x00008073,
        0x00004073,
        0x30001073,
        0x30200073,
        0x1010202F,
        0x0000003B,
    ],
    ids=[
        "zero",
        "compressed",
        "unknown",
        "fence.i",
        "invalid-ecall-rd",
        "invalid-ecall-rs1",
        "reserved-system-funct3",
        "csr",
        "mret",
        "lr.w-invalid-rs2",
        "rv64-addw",
    ],
)
def test_unsupported_instructions(word):
    with pytest.raises(ValueError, match=f"0x{word:08x}"):
        decode(word)


@pytest.mark.parametrize("word", [-1, 1 << 32, (1 << 32) | 0x13])
def test_word_must_fit_unsigned_32_bits(word):
    with pytest.raises(ValueError, match="unsigned 32-bit"):
        decode(word)


@pytest.mark.parametrize("pred,succ,fm", [(0, 0, 0), (15, 15, 0), (3, 3, 8), (8, 1, 15)])
def test_fence_masks_and_ignored_register_fields(pred, succ, fm):
    word = (fm << 28) | (pred << 24) | (succ << 20) | (31 << 15) | (17 << 7) | 0x0F
    assert decode(word) == Instruction(word, "FENCE", pred=pred, succ=succ, fm=fm)


@pytest.mark.parametrize("funct3", range(1, 8))
def test_misc_mem_rejects_non_fence_encodings(funct3):
    with pytest.raises(ValueError):
        decode((funct3 << 12) | 0x0F)
