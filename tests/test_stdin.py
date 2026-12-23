"""Independent per-Hart stdin, event-driven waiting, and cached buffer writes."""

from dataclasses import replace

import pytest

from src.core.event import Event, EventComponent, EventOperation
from src.io.console import Console
from src.memory.memory import DMEM_BASE
from src.system import System
from tests.test_cache import run
from tests.test_system import EXIT, make_system


def input_system(cores=4, mode="No cache", *, size=4):
    base = make_system([0x00000073, *EXIT], cores=cores)
    config = replace(
        base.config,
        system=replace(
            base.config.system,
            keeping_event=0,
            use_cache=mode != "No cache",
            protocol="NONE" if mode in ("No cache", "Cache") else mode,
        ),
    )
    system = System(config, base.loader)
    for hart in system.harts:
        hart.write_reg(17, 63)
        hart.write_reg(10, 0)
        hart.write_reg(11, DMEM_BASE + hart.hart_id * 64 + 15)
        hart.write_reg(12, size)
    return system


def test_waiting_yields_one_event_per_cycle_without_blocking_other_harts():
    system = input_system()
    system.harts[3].pc = 4  # H3 exits while the other three wait.
    system.run(1000)
    assert system.harts[3].exited
    assert {hart for hart, waiting in system.console.waiting_for_input.items() if waiting} == {
        0,
        1,
        2,
    }
    for task in system.active_transactions:
        waits = task.events[1:]
        assert len(waits) == 1000
        assert all(type(event) is Event for event in waits)
        assert all(event.component is EventComponent.CONSOLE for event in waits)
        assert all(event.operation is EventOperation.WAIT for event in waits)
        assert all(event.required_cycles == 1 for event in waits)
        assert [event.start_cycle for event in waits] == list(range(1, 1001))
        assert [event.completed_cycle for event in waits[:-1]] == list(range(2, 1001))
        assert task.events[-1].completed_cycle is None
    assert system.events == []
    system.console.queue_input(1, b"abcd")
    assert system.console.waiting_for_input[1] is False
    system.run(100)
    assert system.harts[1].exited
    assert system.peek(DMEM_BASE + 64 + 15, 4, read_byte=True) == b"abcd"
    assert {hart for hart, waiting in system.console.waiting_for_input.items() if waiting} == {0, 2}
    system.reset()
    assert not system.console.waiting_for_input
    assert not system.console.input_buffers


@pytest.mark.parametrize("mode", ["No cache", "Cache", "MSI", "MESI", "MOESI"])
def test_independent_input_crosses_cache_lines(mode):
    system = input_system(mode=mode)
    for hart in system.harts:
        system.console.queue_input(hart.hart_id, f"H{hart.hart_id}!\n".encode())
    system.run(3000)
    assert system.finished and not system.failed
    for hart in system.harts:
        assert (
            system.peek(DMEM_BASE + hart.hart_id * 64 + 15, 4, read_byte=True, hart_id=hart.hart_id)
            == f"H{hart.hart_id}!\n".encode()
        )


@pytest.mark.parametrize("mode", ["MSI", "MESI", "MOESI"])
def test_input_invalidates_peer_cache_copy(mode):
    system = input_system(cores=2, mode=mode, size=1)
    address = DMEM_BASE + 15
    run(system.caches[1].request_read(address, 1))
    system.harts[1].pc = 4
    system.console.queue_input(0, b"X")
    system.run(1000)
    value, _ = run(system.caches[1].request_read(address, 1))
    assert value == ord("X")


def test_input_delivery_order_never_shares_input():
    system = input_system()
    system.run(3)
    console = system.console
    for target in (2, 0, 3, 1):
        assert console.waiting_for_input[target]
        console.queue_input(target, bytes([65 + target]) * 4)
    assert not any(console.waiting_for_input.values())
    system.run(1000)
    for hart in system.harts:
        assert (
            system.peek(DMEM_BASE + hart.hart_id * 64 + 15, 4, read_byte=True)
            == bytes([65 + hart.hart_id]) * 4
        )


def test_eof_is_per_hart_and_follows_buffered_data():
    console = Console()
    console.queue_input(0, b"ab")
    console.close_input(0)
    assert run(console.read_input(0, 1))[0] == b"a"
    assert run(console.read_input(0, 10))[0] == b"b"
    assert run(console.read_input(0, 10))[0] == b""
    task = console.read_input(1, 10)
    event = next(task)
    event.start(2)
    assert console.waiting_for_input[1]
    assert not event.done(2)
    assert event.done(3)
    next_event = next(task)
    assert next_event is not event and type(next_event) is Event
    next_event.start(3)
    console.queue_input(1, b"one\n")
    assert not console.waiting_for_input[1]
    assert next_event.done(4)
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value == b"one\n"
    console.reset_hart(0)
    assert 0 not in console.input_closed_harts
    console.queue_input(0, b"again")


def test_read_wait_empty_feed_eof_cancel_and_repeated_reads():
    console = Console()
    task = console.read_input(0, 2)
    assert next(task).required_cycles == 1
    console.queue_input(0, b"")
    assert console.waiting_for_input[0]
    assert next(task).required_cycles == 1
    console.queue_input(0, b"abc")
    assert not console.waiting_for_input[0]
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value == b"ab"
    assert run(console.read_input(0, 2)) == (b"c", [])
    task = console.read_input(0, 2)
    next(task)
    assert console.waiting_for_input[0]
    console.close_input(0)
    assert not console.waiting_for_input[0]
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value == b""
    other = console.read_input(1, 2)
    next(other)
    assert console.waiting_for_input[1]
    other.close()
    assert not console.waiting_for_input[1]


def test_zero_length_and_eof_reads_return_zero_without_writing():
    for size in (0, 4):
        system = input_system(cores=1, size=size)
        if size:
            system.console.close_input(0)
        system.step()
        assert system.harts[0].pc == 4
        assert system.harts[0].read_reg(10) == 0
        assert not any(system.console.waiting_for_input.values())
        assert all(
            event.component is not EventComponent.MEMORY for event in system.transactions[0].events
        )


def test_invalid_fd_fails_before_waiting():
    system = input_system(cores=1)
    system.harts[0].write_reg(10, 1)
    with pytest.raises(ValueError, match="unsupported read fd"):
        system.step()
    assert not any(system.console.waiting_for_input.values())
