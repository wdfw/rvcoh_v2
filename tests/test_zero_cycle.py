"""Zero-cycle instructions settle before the clock advances, including after I/O."""

import pytest

from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.memory.memory import DMEM_BASE
from tests.helpers import pending_events
from tests.test_system import EXIT, LOAD, NOP, STORE, make_system


def build(words, **kwargs):
    return make_system(words, latencies=dict.fromkeys(DEFAULT_INSTRUCTION_LATENCIES, 0), **kwargs)


@pytest.mark.parametrize("cores", [1, 4])
def test_all_zero_instructions_exit_at_cycle_zero_and_replay(cores):
    system = build([NOP, *EXIT], cores=cores)
    assert system.run(0) == 0 and not system.events
    assert system.run() == 0 and system.finished
    history = list(system.events)
    assert len(history) == cores * 4
    assert all(e.start_cycle == e.completed_cycle == 0 for _, e in history)
    assert not pending_events(system) and system.active_transactions == []
    system.reset()
    assert system.run() == 0 and system.events == history


@pytest.mark.parametrize("cores", [1, 4])
@pytest.mark.parametrize("bus,memory", [(0, 0), (0, 3), (2, 0), (2, 3)])
def test_zero_cpu_chains_through_memory_and_exits_at_exact_limit(cores, bus, memory):
    system = build(
        [STORE, LOAD, *EXIT], cores=cores, bus=bus, memory=memory, limit=2 * (bus + memory) or None
    )
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    assert system.run() == 2 * (bus + memory)
    assert system.finished and all(h.read_reg(3) == 42 for h in system.harts)
    assert system.dmem.peek(DMEM_BASE, 4) == 42
    assert all(e.completed_cycle - e.start_cycle == e.required_cycles for _, e in system.events)


def test_pause_resume_at_memory_completion_runs_zero_cpu_chain_same_cycle():
    paused = build([LOAD, *EXIT])
    continuous = build([LOAD, *EXIT])
    for system in (paused, continuous):
        system.harts[0].write_reg(1, DMEM_BASE)
        system.dmem.write(DMEM_BASE, 91, 4)
    assert paused.run(2) == 2
    assert paused.harts[0].pc == 0 and paused.harts[0].read_reg(3) == 0
    assert pending_events(paused)[0][1].message.startswith("DMEM")
    assert paused.run() == 3 and continuous.run() == 5
    assert paused.events == continuous.events
    assert paused.harts[0].regs == continuous.harts[0].regs
    assert paused.events[-1][1].completed_cycle == 5


def test_mixed_execution_latencies_have_no_scheduler_overhead():
    system = make_system([0x00100093, NOP, *EXIT], latencies={"ADDI": 0, "ECALL": 3})
    assert system.run(2) == 2 and not system.finished
    assert system.harts[0].read_reg(1) == 1
    assert pending_events(system)[0][1].start_cycle == 0
    assert system.run() == 1 and system.finished
    assert [e.completed_cycle for _, e in system.events] == [0, 0, 0, 0, 3]


def test_zero_cpu_timeout_retains_pending_memory_and_reset_cancels_it():
    system = build([STORE, *EXIT], limit=4)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.harts[0].write_reg(2, 42)
    with pytest.raises(TimeoutError):
        system.run()
    assert system.cycle == 4 and system.dmem.peek(DMEM_BASE, 4) == 0
    task = system.active_transactions[0]
    event = pending_events(system)[0][1]
    system.reset()
    assert task.task.gi_frame is None and event.completed_cycle is None
    assert system.cycle == 0 and not pending_events(system) and not system.events
