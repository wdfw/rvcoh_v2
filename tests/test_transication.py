"""Task-level event histories preserve generator execution and timing."""

from dataclasses import replace

import pytest

from src.core.event import Event, Transication
from src.system import System
from tests.helpers import pending_events
from tests.test_system import DMEM_BASE, EXIT, LOAD, STORE, make_system


def test_nested_events_are_recorded_without_running_ahead():
    events = [Event(1, "CPU"), Event(2, "Bus"), Event(3, "MM")]

    def memory():
        yield events[2]
        return 42

    def task():
        yield events[0]
        yield events[1]
        return (yield from memory())

    transaction = Transication(2, task())
    assert transaction.events == []
    assert not transaction.done()
    assert iter(transaction) is transaction
    for index, expected in enumerate(events):
        assert next(transaction) is expected
        assert transaction.events == events[: index + 1]
    events[0].start(0)
    events[0].done(1)
    assert transaction.events[0].completed_cycle == 1
    events[-1].start(3)
    events[-1].done(6)
    assert not transaction.done()
    with pytest.raises(StopIteration) as stopped:
        next(transaction)
    assert stopped.value.value == 42
    assert transaction.hart_id == 2 and transaction.events == events
    assert transaction.done()


def test_close_runs_cleanup_and_keeps_history():
    cleaned = []

    def task():
        try:
            yield Event(5)
            yield Event(1)
        finally:
            cleaned.append(True)

    transaction = Transication(0, task())
    event = next(transaction)
    transaction.close()
    assert cleaned == [True]
    assert transaction.task.gi_frame is None
    assert transaction.events == [event]
    assert event.completed_cycle is None
    assert not transaction.done()


def test_task_error_preserves_events_and_propagates():
    def task():
        yield Event(0)
        raise ValueError("task failed")

    transaction = Transication(0, task())
    event = next(transaction)
    with pytest.raises(ValueError, match="task failed"):
        next(transaction)
    assert transaction.events == [event]
    assert not transaction.done()


@pytest.mark.parametrize("cores", [1, 2])
@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
def test_system_keeps_latest_completed_transaction_per_hart(cores, mode):
    direct = make_system([STORE, LOAD, *EXIT], cores=cores)
    config = replace(
        direct.config,
        system=replace(
            direct.config.system,
            use_cache=mode != "DIRECT",
            protocol="NONE" if mode == "DIRECT" else mode,
        ),
    )
    system = System(config, direct._loader)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    system.step()
    assert all(not transaction.done() for transaction in system.active_transactions)
    assert all(event.completed_cycle is not None for _, event in system.events)
    assert all(event.completed_cycle is None for _, event in pending_events(system))
    system.run()
    assert system.active_transactions == []
    assert len(system.transactions) == cores
    for hart_id in range(cores):
        latest = system.transactions[hart_id]
        assert latest.hart_id == hart_id
        completed = [event for owner, event in system.events if owner == hart_id]
        assert latest.events == completed[-len(latest.events) :]
        assert latest.done() and latest.task.gi_frame is None
    system.reset()
    assert system.active_transactions == [] and system.events == []
    assert system.transactions == [None] * cores


def test_reset_cancels_active_transactions_without_losing_external_history():
    system = make_system([LOAD, *EXIT])
    system.harts[0].write_reg(1, DMEM_BASE)
    system.step()
    transaction = system.active_transactions[0]
    event = transaction.events[-1]
    system.reset()
    assert system.active_transactions == [] and system.events == []
    assert system.transactions == [None]
    assert transaction.task.gi_frame is None
    assert transaction.events[-1] is event and event.completed_cycle is None


def test_task_without_events_completes_on_resume():
    def task():
        yield from ()
        return 42

    transaction = Transication(0, task())
    assert not transaction.done()
    with pytest.raises(StopIteration) as stopped:
        next(transaction)
    assert stopped.value.value == 42
    assert transaction.done() and transaction.events == []
