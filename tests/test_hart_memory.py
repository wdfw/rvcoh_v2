"""CPU-to-Bus-to-DMEM waits, access semantics, and completion ordering."""

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig
from src.config.memory import DmemConfig, ImemConfig
from src.core.instruction import Instruction
from src.cpu.hart import Hart
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory
from tests.helpers import finish_execute, run_task


@pytest.fixture
def hart():
    core = Hart(
        HartConfig(hart_id=1, entry_point=16),
        InstructionMemory(ImemConfig(size=64)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )
    core.write_reg(1, DMEM_BASE)
    return core


@pytest.mark.parametrize("latency", [1, 3, 20])
@pytest.mark.parametrize(
    "op,size,value,expected",
    [
        ("LB", 1, 0x80, -128),
        ("LH", 2, 0x8000, -32768),
        ("LW", 4, 0x80000000, 0x80000000),
        ("LBU", 1, 0xFF, 255),
        ("LHU", 2, 0xFFFF, 65535),
    ],
)
def test_load_reads_at_completion_without_register_write(hart, latency, op, size, value, expected):
    hart.memory_port.dmem.read_latency = latency
    result = run_task(hart.execute(Instruction(0, op, rd=3, rs1=1, imm=0)))
    before = hart.regs.copy()
    task = hart.memory_access(result)
    event = next(task)
    assert event.required_cycles == latency
    event.start(5)
    assert event.done(5 + latency - 1) is False
    assert result.value is None
    hart.memory_port.dmem.write(DMEM_BASE, value, size)
    assert event.done(5 + latency) is True
    assert _finish(task) is result
    assert result.value == expected
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("op,size", [("SB", 1), ("SH", 2), ("SW", 4)])
def test_store_waits_and_uses_captured_operands(hart, op, size):
    hart.write_reg(2, 0x12345678)
    result = run_task(hart.execute(Instruction(0, op, rs1=1, rs2=2, imm=0)))
    task = hart.memory_access(result)
    event = next(task)
    event.start(5)
    hart.write_reg(1, DMEM_BASE + 4)
    hart.write_reg(2, 0)
    before = hart.regs.copy()
    assert event.done(7) is False
    assert hart.memory_port.dmem.peek(DMEM_BASE, 8) == 0
    assert event.done(8) is True
    assert _finish(task) is result
    assert hart.memory_port.dmem.peek(DMEM_BASE, size) == 0x12345678 & ((1 << (8 * size)) - 1)
    assert hart.memory_port.dmem.peek(DMEM_BASE + 4, 4) == 0
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("op", ["LH", "LW", "SH", "SW"])
@pytest.mark.parametrize("address,error", [(DMEM_BASE + 1, ValueError), (0, IndexError)])
def test_bad_access_fails_before_yielding_event(hart, op, address, error):
    hart.write_reg(1, address)
    store = op.startswith("S")
    result = run_task(hart.execute(Instruction(0, op, rs1=1, rs2=2 if store else None, imm=0)))
    before = hart.regs.copy()
    with pytest.raises(error, match="Hart 1, PC=.*address|Hart 1, PC=.*out of range"):
        next(hart.memory_access(result))
    assert hart.memory_port.dmem.peek(DMEM_BASE, 64) == 0
    assert hart.regs == before and hart.pc == 16


def test_non_memory_instruction_passes_through_without_event(hart):
    result = run_task(hart.execute(hart.decode(0x00500193)))
    assert _finish(hart.memory_access(result)) is result
    assert result.value == 5


@pytest.mark.parametrize("size", [0, 5])
def test_ecall_output_is_an_immediate_snapshot_without_event(hart, size):
    hart.write_reg(17, 64)
    hart.write_reg(10, 1)
    hart.write_reg(11, DMEM_BASE + 1 if size else 0xFFFFFFFF)
    hart.write_reg(12, size)
    hart.memory_port.dmem.write(DMEM_BASE + 1, b"a\x00b\nc", 5, write_byte=True)
    result = run_task(hart.execute(hart.decode(0x73)))
    before = hart.regs.copy()
    assert _finish(hart.memory_access(result)) is result
    assert result.stdout_data == (b"a\x00b\nc" if size else b"")
    hart.memory_port.dmem.reset()
    assert result.stdout_data == (b"a\x00b\nc" if size else b"")
    assert hart.regs == before and hart.pc == 16


@pytest.mark.parametrize("phase", ["execute", "memory"])
def test_closing_step_during_wait_prevents_store(hart, phase):
    hart.imem.write(16, 0x0020A023, 4)
    hart.write_reg(2, 42)
    task = hart.step()
    if phase == "memory":
        finish_execute(task, cycle=4)
    event = next(task)
    event.start(5)
    task.close()
    assert hart.memory_port.dmem.peek(DMEM_BASE, 4) == 0
    assert hart.pc == 16


def _finish(task):
    with pytest.raises(StopIteration) as completed:
        next(task)
    return completed.value.value
