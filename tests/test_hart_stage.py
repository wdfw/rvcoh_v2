"""Hart observation follows execution without adding events or clock cycles."""

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig
from src.config.memory import DmemConfig, ImemConfig
from src.core.hart_stage import HartStage
from src.cpu.hart import Hart
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory
from tests.test_cache import run


def make_hart(word):
    imem = InstructionMemory(ImemConfig(size=16))
    imem.write(0, word, 4)
    return Hart(
        HartConfig(),
        imem,
        Bus(BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )


def test_all_stages_and_completed_instruction(monkeypatch):
    hart = make_hart(0x00700293)  # addi t0, zero, 7
    assert hart.stage is HartStage.IDLE and hart.current_instruction is None
    observed = []

    def observe(name, stage):
        original = getattr(hart, name)

        def call(*args):
            assert hart.stage is stage
            observed.append(stage)
            return original(*args)

        monkeypatch.setattr(hart, name, call)

    for name, stage in [
        ("fetch", HartStage.FETCH),
        ("decode", HartStage.DECODE),
        ("execute", HartStage.EXECUTE),
        ("memory_access", HartStage.MEMORY_ACCESS),
        ("write_back", HartStage.WRITE_BACK),
    ]:
        observe(name, stage)
    result, events = run(hart.step())
    assert len(observed) == 5
    assert len(events) == 1
    assert hart.stage is HartStage.IDLE
    assert hart.current_instruction is result.instruction
    assert hart.current_instruction.op == "ADDI"
    assert hart.read_reg(5) == 7 and hart.pc == 4
    hart.reset()
    assert hart.stage is HartStage.IDLE and hart.current_instruction is None


def test_waiting_stages_and_debug_decode_are_read_only():
    hart = make_hart(0x00032283)  # lw t0, 0(t1)
    hart.write_reg(6, DMEM_BASE)
    hart.memory_port.dmem.write(DMEM_BASE, 42, 4)
    task = hart.step()
    events = [next(task)]
    instruction = hart.current_instruction
    assert instruction.op == "LW" and hart.stage is HartStage.EXECUTE
    assert hart.decode(hart.fetch()) == instruction
    assert hart.stage is HartStage.EXECUTE and hart.current_instruction is instruction
    events.append(next(task))  # Bus transfer
    assert hart.stage is HartStage.MEMORY_ACCESS
    events.append(next(task))  # DMEM wait
    assert hart.stage is HartStage.MEMORY_ACCESS
    with pytest.raises(StopIteration):
        next(task)
    assert [event.required_cycles for event in events] == [1, 2, 3]
    assert hart.stage is HartStage.IDLE and hart.read_reg(5) == 42


def test_exit_is_preserved_until_reset():
    hart = make_hart(0x00000073)
    hart.write_reg(17, 93)
    run(hart.step())
    assert hart.stage is HartStage.EXITED and hart.exited
    assert hart.current_instruction.op == "ECALL"
    assert run(hart.step()) == (None, [])
    assert hart.stage is HartStage.EXITED
    hart.reset()
    assert hart.stage is HartStage.IDLE and hart.current_instruction is None


def test_failed_decode_clears_previous_instruction_and_keeps_stage():
    hart = make_hart(0x00700293)
    run(hart.step())
    with pytest.raises(ValueError):
        next(hart.step())  # next word is zero, not a supported instruction
    assert hart.stage is HartStage.DECODE
    assert hart.current_instruction is None
