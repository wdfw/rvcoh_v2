"""Architectural commits, stdout delivery, and exit/reset behavior."""

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig
from src.config.hart import WORD_MASK
from src.config.memory import DmemConfig, ImemConfig
from src.core.instruction import Instruction
from src.cpu.hart import Hart
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory
from tests.helpers import finish_execute, run_task


@pytest.fixture
def hart():
    return Hart(
        HartConfig(hart_id=2),
        InstructionMemory(ImemConfig(size=64)),
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )


@pytest.mark.parametrize("rd", [0, 1, 31])
@pytest.mark.parametrize("value", [-1, 0, 0x100000001])
def test_register_write_truncates_and_preserves_x0(hart, rd, value):
    result = run_task(hart.execute(Instruction(0, "LUI", rd=rd, imm=value)))
    assert hart.pc == 0 and hart.read_reg(rd) == 0
    hart.write_back(result)
    assert hart.read_reg(rd) == (value & WORD_MASK if rd else 0)
    assert hart.pc == 4


@pytest.mark.parametrize("op", ["BEQ", "BNE", "JAL", "JALR", "FENCE"])
def test_control_flow_commits_pc_and_link(hart, op):
    hart.write_reg(1, 16)
    before = hart.regs.copy()
    jump = op in ("JAL", "JALR")
    result = run_task(hart.execute(Instruction(0, op, rd=3 if jump else None, rs1=1, rs2=1, imm=8)))
    hart.write_back(result)
    assert hart.pc == (24 if op == "JALR" else 8 if op in ("BEQ", "JAL") else 4)
    if jump:
        before[3] = 4
    assert hart.regs == before


@pytest.mark.parametrize("latency", [0, 1, 5])
def test_load_writes_register_only_after_event_completion(hart, latency):
    hart.memory_port.dmem.read_latency = latency
    hart.imem.write(0, 0x00008183, 4)  # LB x3, 0(x1)
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(3, 42)
    hart.memory_port.dmem.write(DMEM_BASE, 0x80, 1)
    task = hart.step()
    finish_execute(task, cycle=9)
    event = next(task)
    event.start(10)
    assert hart.pc == 0 and hart.read_reg(3) == 42
    assert event.done(10 + latency)
    _finish(task)
    assert hart.pc == 4 and hart.read_reg(3) == 0xFFFFFF80


def test_output_commits_at_write_back_and_exit_flushes_tail(hart):
    hart.write_reg(17, 64)
    hart.write_reg(10, 1)
    hart.write_reg(11, DMEM_BASE)
    hart.write_reg(12, 8)
    hart.memory_port.dmem.write(DMEM_BASE, b"one\ntail", 8, write_byte=True)
    result = run_task(hart.execute(hart.decode(0x73)))
    _finish(hart.memory_access(result))
    assert hart.console.output_lines == [] and hart.read_reg(10) == 1
    hart.write_back(result)
    assert hart.console.take_output_lines() == [(2, b"one")]
    assert hart.console.take_output_lines() == []
    assert hart.read_reg(10) == 8 and hart.pc == 4
    hart.write_reg(17, 93)
    hart.write_reg(10, -1)
    result = run_task(hart.execute(hart.decode(0x73)))
    assert not hart.exited and hart.exit_code is None
    hart.write_back(result)
    assert hart.exited and hart.exit_code == WORD_MASK and hart.pc == 4
    assert hart.console.take_output_lines() == [(2, b"tail")]
    assert _finish(hart.step()) is None


def test_zero_length_write_returns_zero(hart):
    hart.write_reg(17, 64)
    hart.write_reg(10, 1)
    hart.write_reg(11, WORD_MASK)
    hart.write_reg(12, 0)
    hart.imem.write(0, 0x73, 4)
    run_task(hart.step())
    assert hart.read_reg(10) == 0 and hart.pc == 4
    assert hart.console.take_output_lines() == []


def test_reset_clears_exit_and_output_but_keeps_memory(hart):
    hart.console.write_output(2, b"line\ntail")
    hart.imem.write(0, 0x73, 4)
    hart.write_reg(17, 93)
    hart.write_reg(10, 0)
    run_task(hart.step())
    assert hart.exited and hart.exit_code == 0
    hart.reset()
    assert not hart.exited and hart.exit_code is None
    assert hart.pc == 0 and hart.read_reg(10) == 2
    assert hart.console.output_lines == [] and hart.console.output_buffers == {}
    assert hart.imem.peek(0, 4) == 0x73


def test_store_load_and_exit_program(hart):
    words = [0x02A00113, 0x0020A023, 0x0000A183, 0x00018513, 0x05D00893, 0x73]
    for address, word in enumerate(words):
        hart.imem.write(address * 4, word, 4)
    hart.write_reg(1, DMEM_BASE)
    waits = 0
    for _ in words:
        task = hart.step()
        finish_execute(task)
        try:
            event = next(task)
        except StopIteration:
            continue
        event.start(1)
        assert event.done(1 + event.required_cycles)
        waits += 1
        _finish(task)
    assert waits == 2 and hart.memory_port.dmem.peek(DMEM_BASE, 4) == 42
    assert hart.read_reg(3) == 42
    assert hart.exited and hart.exit_code == 42 and hart.pc == 20


def _finish(task):
    with pytest.raises(StopIteration) as completed:
        next(task)
    return completed.value.value
