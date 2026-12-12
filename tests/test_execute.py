"""Execute-stage results and architectural state boundaries for RV32IM."""

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig
from src.config.hart import A0_REG, A1_REG, A2_REG, A7_REG, WORD_MASK
from src.config.memory import DmemConfig, ImemConfig
from src.core.instruction import Instruction
from src.cpu.hart import Hart
from src.memory.memory import DataMemory, InstructionMemory
from tests.helpers import run_task


@pytest.fixture
def hart():
    return Hart(
        HartConfig(hart_id=2, entry_point=16),
        InstructionMemory(ImemConfig(size=64)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )


@pytest.mark.parametrize(
    "op,left,right,expected",
    [
        ("ADD", 0xFFFFFFFF, 1, 0x100000000),
        ("SUB", 0, 1, -1),
        ("SLL", 1, 33, 2),
        ("SLT", -1, 1, 1),
        ("SLTU", -1, 1, 0),
        ("XOR", 0xAA, 0xFF, 0x55),
        ("SRL", -1, 36, 0x0FFFFFFF),
        ("SRA", -16, 2, -4),
        ("OR", 0xA0, 0x05, 0xA5),
        ("AND", 0xAB, 0xF0, 0xA0),
        ("MUL", 7, 3, 21),
        ("MULH", -7, 3, -1),
        ("MULHSU", -1, -1, -1),
        ("MULHU", -1, -1, 0xFFFFFFFE),
        ("DIV", -7, 3, -2),
        ("DIVU", 7, 3, 2),
        ("REM", -7, 3, -1),
        ("REMU", 7, 3, 1),
    ],
)
def test_register_alu_does_not_commit(hart, op, left, right, expected):
    hart.write_reg(1, left)
    hart.write_reg(2, right)
    before = hart.regs.copy()
    instruction = Instruction(0, op, rd=1, rs1=1, rs2=2)
    result = run_task(hart.execute(instruction))
    assert result.instruction is instruction
    assert result.value == expected
    assert result.next_pc == 20
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize(
    "op,left,imm,expected",
    [
        ("ADDI", 0, -1, WORD_MASK),
        ("SLTI", -1, 1, 1),
        ("SLTIU", 1, -1, 1),
        ("XORI", 0xFF, -1, 0xFFFFFF00),
        ("ORI", 0xA0, 5, 0xA5),
        ("ANDI", 0xAB, 15, 11),
        ("SLLI", 1, 31, 0x80000000),
        ("SRLI", -1, 31, 1),
        ("SRAI", -1, 31, -1),
    ],
)
def test_immediate_alu_normalizes_signed_immediates(hart, op, left, imm, expected):
    hart.write_reg(1, left)
    before = hart.regs.copy()
    result = run_task(hart.execute(Instruction(0, op, rd=3, rs1=1, imm=imm)))
    assert result.value == expected
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("word,expected", [(0xFFFFF0B7, -4096), (0xFFFFF097, -4080)])
def test_upper_immediates(hart, word, expected):
    result = run_task(hart.execute(hart.decode(word)))
    assert result.value == expected
    assert hart.pc == 16 and hart.read_reg(1) == 0


@pytest.mark.parametrize("word", [0x008000EF, 0x000080E7])
def test_jump_uses_old_source_and_defers_link_write(hart, word):
    hart.write_reg(1, 25)
    result = run_task(hart.execute(hart.decode(word)))
    assert result.next_pc == 24 and result.value == 20
    assert hart.pc == 16 and hart.read_reg(1) == 25


@pytest.mark.parametrize(
    "op,left,right,taken",
    [
        ("BEQ", 1, 1, True),
        ("BEQ", 1, 2, False),
        ("BNE", 1, 2, True),
        ("BNE", 1, 1, False),
        ("BLT", -1, 1, True),
        ("BLT", 1, -1, False),
        ("BGE", 1, -1, True),
        ("BGE", -1, 1, False),
        ("BLTU", 1, -1, True),
        ("BLTU", -1, 1, False),
        ("BGEU", -1, 1, True),
        ("BGEU", 1, -1, False),
    ],
)
def test_branch_signedness_and_next_pc(hart, op, left, right, taken):
    hart.write_reg(1, left)
    hart.write_reg(2, right)
    before = hart.regs.copy()
    result = run_task(hart.execute(Instruction(0, op, rs1=1, rs2=2, imm=-8)))
    assert result.next_pc == (8 if taken else 20)
    assert result.value is None
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("op", ["JAL", "JALR", "BEQ"])
def test_taken_misaligned_target_raises_without_committing(hart, op):
    hart.write_reg(1, 0)
    before = hart.regs.copy()
    instruction = Instruction(0, op, rd=1, rs1=1, rs2=1, imm=2)
    with pytest.raises(ValueError, match="Hart 2, PC=.*misaligned"):
        run_task(hart.execute(instruction))
    assert hart.regs == before and hart.pc == 16


def test_untaken_branch_does_not_check_target_alignment(hart):
    result = run_task(hart.execute(Instruction(0, "BNE", rs1=0, rs2=0, imm=2)))
    assert result.next_pc == 20


@pytest.mark.parametrize("op", ["LB", "LH", "LW", "LBU", "LHU", "SB", "SH", "SW"])
def test_memory_instructions_only_capture_address_and_store_value(hart, op):
    hart.write_reg(1, 0xFFFFFFFF)
    hart.write_reg(2, 0x12345678)
    store = op.startswith("S")
    instruction = Instruction(
        0, op, rd=None if store else 3, rs1=1, rs2=2 if store else None, imm=2
    )
    before = hart.regs.copy()
    result = run_task(hart.execute(instruction))
    assert result.address == 1  # alignment/range checks belong to memory access
    assert result.value == (0x12345678 if store else None)
    assert hart.regs == before and hart.pc == 16
    hart.write_reg(2, 0)
    if store:
        assert result.value == 0x12345678


def test_next_pc_wraps_to_32_bits(hart):
    hart.pc = 0xFFFFFFFC
    result = run_task(hart.execute(hart.decode(0x00000013)))
    assert result.next_pc == 0
    assert hart.pc == 0xFFFFFFFC


@pytest.mark.parametrize("op", ["JAL", "JALR", "BEQ"])
@pytest.mark.parametrize("base,offset,expected", [(0xFFFFFFFC, 8, 4), (0, -4, 0xFFFFFFFC)])
def test_control_flow_next_pc_wraps(hart, op, base, offset, expected):
    hart.pc = base
    hart.write_reg(1, base)
    instruction = Instruction(0, op, rd=2, rs1=1, rs2=1, imm=offset)
    result = run_task(hart.execute(instruction))
    assert result.next_pc == expected
    assert hart.pc == base


def test_fence_is_side_effect_free(hart):
    before = hart.regs.copy()
    result = run_task(hart.execute(hart.decode(0x0FF0000F)))
    assert result.value is None and result.address is None
    assert result.next_pc == 20
    assert hart.regs == before and hart.pc == 16


def test_ebreak_decode_raises_with_context(hart):
    before = hart.regs.copy()
    with pytest.raises(ValueError, match="Hart 2, PC=.*unsupported.*0x00100073"):
        hart.decode(0x00100073)
    assert hart.regs == before and hart.pc == 16


def test_ecall_exit_captures_code_without_exiting(hart):
    hart.write_reg(A7_REG, 93)
    hart.write_reg(A0_REG, -1)
    before = hart.regs.copy()
    result = run_task(hart.execute(hart.decode(0x73)))
    assert result.exit_code == WORD_MASK and result.next_pc == 16
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("size", [0, 4])
def test_ecall_write_captures_buffer_parameters_without_reading(hart, size):
    hart.write_reg(A7_REG, 64)
    hart.write_reg(A0_REG, 1)
    hart.write_reg(A1_REG, 0x80000001)
    hart.write_reg(A2_REG, size)
    before = hart.regs.copy()
    result = run_task(hart.execute(hart.decode(0x73)))
    assert result.stdout_address == 0x80000001 and result.stdout_size == size
    assert result.exit_code is None and result.next_pc == 20
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("number,fd", [(1, 1), (64, 2)])
def test_ecall_rejects_unsupported_service_or_fd(hart, number, fd):
    hart.write_reg(A7_REG, number)
    hart.write_reg(A0_REG, fd)
    before = hart.regs.copy()
    with pytest.raises(ValueError, match="Hart 2, PC=.*unsupported"):
        run_task(hart.execute(hart.decode(0x73)))
    assert hart.regs == before and hart.pc == 16


def test_fetch_decode_execute_leaves_state_for_later_stages(hart):
    hart.imem.write(16, 0x00108093, 4)
    hart.write_reg(1, WORD_MASK)
    result = run_task(hart.execute(hart.decode(hart.fetch())))
    assert result.value == 0x100000000 and result.next_pc == 20
    assert hart.read_reg(1) == WORD_MASK and hart.pc == 16
