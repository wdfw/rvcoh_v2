"""Five-stage stepping with event-driven DMEM and completed write-back."""

from unittest.mock import Mock

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig, InstructionConfig
from src.config.memory import DmemConfig, ImemConfig
from src.cpu.hart import Hart
from src.memory.memory import DataMemory, InstructionMemory
from tests.helpers import finish_execute, run_task


@pytest.fixture
def hart():
    imem = InstructionMemory(ImemConfig(size=64))
    imem.write(16, 0x00500093, 4)  # ADDI x1, x0, 5
    return Hart(
        HartConfig(entry_point=16),
        imem,
        Bus(BusConfig(latency=0), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))),
    )


def test_step_calls_each_stage_in_order(hart, monkeypatch):
    names = ["fetch", "decode", "execute", "memory_access", "write_back"]
    calls = Mock()
    for name in names:
        method = Mock(wraps=getattr(hart, name))
        monkeypatch.setattr(hart, name, method)
        calls.attach_mock(method, name)
    result = run_task(hart.step())
    assert [entry[0] for entry in calls.mock_calls] == names
    hart.decode.assert_called_once_with(0x00500093)
    hart.execute.assert_called_once_with(result.instruction)
    hart.memory_access.assert_called_once_with(result)
    hart.write_back.assert_called_once_with(result)
    assert result.value == 5 and result.next_pc == 20


def test_step_commits_and_fetches_the_next_instruction(hart):
    hart.imem.write(20, 0x00308113, 4)  # ADDI x2, x1, 3
    memory = hart.imem.peek(0, 64, read_byte=True)
    first = run_task(hart.step())
    second = run_task(hart.step())
    assert first.instruction.op == "ADDI" and first.value == 5
    assert second.value == 8
    assert hart.pc == 24 and hart.read_reg(1) == 5 and hart.read_reg(2) == 8
    assert hart.imem.peek(0, 64, read_byte=True) == memory


def test_execute_event_delays_write_back_and_records_instruction(hart):
    hart.instruction_config = InstructionConfig({"ADDI": 1})
    task = hart.step()
    event = next(task)
    assert event.message == "CPU execute ADDI, PC=0x00000010"
    assert event.required_cycles == 1
    event.start(7)
    assert not event.done(7)
    assert hart.pc == 16 and hart.read_reg(1) == 0
    assert event.done(8)
    result = _finish(task)
    assert result.value == 5 and hart.read_reg(1) == 5 and hart.pc == 20


def test_execute_event_delays_exit(hart):
    hart.imem.write(16, 0x73, 4)
    hart.write_reg(17, 93)
    task = hart.step()
    finish_execute(task)
    assert not hart.exited and hart.exit_code is None
    _finish(task)
    assert hart.exited and hart.exit_code == 0


@pytest.mark.parametrize("word", [0x0000A183, 0x0020A023])
def test_step_waits_for_memory_before_write_back(hart, monkeypatch, word):
    hart.imem.write(16, word, 4)
    hart.write_reg(1, 0x80000000)
    hart.write_reg(2, 42)
    before = hart.regs.copy()
    write_back = Mock(wraps=hart.write_back)
    monkeypatch.setattr(hart, "write_back", write_back)
    task = hart.step()
    finish_execute(task, cycle=4)
    event = next(task)
    event.start(5)
    assert event.done(7) is False
    assert hart.memory_port.dmem.peek(0x80000000, 4) == 0
    write_back.assert_not_called()
    assert hart.pc == 16 and hart.regs == before
    assert event.done(8) is True
    result = _finish(task)
    write_back.assert_called_once_with(result)
    assert hart.memory_port.dmem.peek(0x80000000, 4) == (42 if word == 0x0020A023 else 0)
    assert hart.pc == 20 and hart.regs == before


def test_exit_is_committed_and_stops_further_steps(hart):
    hart.imem.write(16, 0x73, 4)
    hart.write_reg(17, 93)
    result = run_task(hart.step())
    assert result.exit_code == hart.read_reg(10)
    assert hart.pc == 16
    assert hart.exited and hart.exit_code == result.exit_code
    assert _finish(hart.step()) is None


@pytest.mark.parametrize("word", [0xFFFFFFFF, 0x00100073])
def test_instruction_error_skips_later_stages(hart, monkeypatch, word):
    hart.imem.write(16, word, 4)
    execute = Mock()
    memory_access = Mock()
    write_back = Mock()
    monkeypatch.setattr(hart, "execute", execute)
    monkeypatch.setattr(hart, "memory_access", memory_access)
    monkeypatch.setattr(hart, "write_back", write_back)
    before = hart.regs.copy()
    with pytest.raises(ValueError):
        next(hart.step())
    execute.assert_not_called()
    memory_access.assert_not_called()
    write_back.assert_not_called()
    assert hart.pc == 16 and hart.regs == before


def test_memory_stage_error_prevents_write_back(hart, monkeypatch):
    monkeypatch.setattr(hart, "memory_access", Mock(side_effect=IndexError("bad address")))
    write_back = Mock()
    monkeypatch.setattr(hart, "write_back", write_back)
    with pytest.raises(IndexError, match="bad address"):
        run_task(hart.step())
    write_back.assert_not_called()


def _finish(task):
    with pytest.raises(StopIteration) as completed:
        next(task)
    return completed.value.value
