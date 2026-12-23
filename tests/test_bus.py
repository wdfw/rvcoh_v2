"""Independent Bus waits, concurrent requests, and Hart-to-memory completion."""

import pytest

from src.bus.bus import Bus
from src.config import BusConfig, HartConfig
from src.config.memory import DmemConfig, ImemConfig
from src.cpu.hart import Hart
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory
from tests.helpers import finish_execute


@pytest.mark.parametrize("bus_latency", [0, 1, 4])
@pytest.mark.parametrize("memory_latency", [0, 3, 20])
@pytest.mark.parametrize("write", [False, True])
def test_transfer_and_memory_delays_add_once(bus_latency, memory_latency, write):
    memory = DataMemory(
        DmemConfig(size=64, read_latency=memory_latency, write_latency=memory_latency)
    )
    bus = Bus(BusConfig(latency=bus_latency), memory)
    memory.write(DMEM_BASE, 12, 4)
    task = bus.request_write(DMEM_BASE, 42, 4) if write else bus.request_read(DMEM_BASE, 4)
    event = next(task)
    cycle = 10
    if bus_latency:
        assert event.message.startswith("Bus")
        assert event.required_cycles == bus_latency
        event.start(cycle)
        assert not event.done(cycle + bus_latency - 1)
        cycle += bus_latency
        assert event.done(cycle)
        event = next(task)
    assert event.message.startswith("DMEM")
    assert event.required_cycles == memory_latency
    event.start(cycle)
    assert memory.peek(DMEM_BASE, 4) == 12
    if memory_latency:
        assert not event.done(cycle + memory_latency - 1)
    cycle += memory_latency
    assert event.done(cycle)
    if not write:
        memory.write(DMEM_BASE, 99, 4)
    assert _finish(task) == (None if write else 99)
    assert cycle == 10 + bus_latency + memory_latency
    assert memory.peek(DMEM_BASE, 4) == (42 if write else 99)


@pytest.mark.parametrize("count", [1, 4, 32])
def test_many_requests_wait_concurrently_without_serializing(count):
    memory = DataMemory(DmemConfig(size=count * 4, read_latency=3, write_latency=3))
    bus = Bus(BusConfig(latency=2), memory)
    tasks = [bus.request_write(DMEM_BASE + i * 4, i + 1, 4) for i in range(count)]
    events = [next(task) for task in tasks]
    assert len({id(event) for event in events}) == count
    for event in events:
        event.start(0)
        assert event.done(2)
    events = [next(task) for task in tasks]
    for event in events:
        event.start(2)
        assert not event.done(4)
        assert event.done(5)
    assert memory.peek(DMEM_BASE, count * 4) == 0
    for task in tasks:
        _finish(task)
    assert [memory.peek(DMEM_BASE + i * 4, 4) for i in range(count)] == list(range(1, count + 1))


def test_accept_new_request_while_previous_one_waits_in_memory():
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=5, write_latency=5))
    )
    first = bus.request_write(DMEM_BASE, 11, 4)
    event = next(first)
    event.start(0)
    assert event.done(2)
    first_memory = next(first)
    first_memory.start(2)
    second = bus.request_write(DMEM_BASE + 4, 22, 4)
    event = next(second)
    event.start(3)
    assert event.done(5)
    second_memory = next(second)
    second_memory.start(5)
    assert not first_memory.done(5)
    assert first_memory.done(7)
    _finish(first)
    assert bus.dmem.peek(DMEM_BASE + 4, 4) == 0
    assert second_memory.done(10)
    _finish(second)
    assert bus.dmem.peek(DMEM_BASE + 4, 4) == 22


def test_byte_access_and_untimed_inspection():
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    )
    data = b"\x00\xffhello"
    task = bus.request_write(DMEM_BASE + 1, data, len(data), write_byte=True)
    assert _run(task) is None
    task = bus.request_read(DMEM_BASE + 1, len(data), read_byte=True)
    assert _run(task) == data
    assert bus.peek(DMEM_BASE + 1, len(data), read_byte=True) == data
    assert bus.peek(DMEM_BASE + 1, 2) == 0xFF00


@pytest.mark.parametrize("phase", ["bus", "memory"])
def test_close_request_during_either_wait_cancels_store(phase):
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    )
    task = bus.request_write(DMEM_BASE, 42, 4)
    event = next(task)
    if phase == "memory":
        event.start(0)
        assert event.done(2)
        next(task)
    task.close()
    assert bus.peek(DMEM_BASE, 4) == 0
    assert _run(bus.request_write(DMEM_BASE, 99, 4)) is None
    assert bus.peek(DMEM_BASE, 4) == 99


def test_same_cycle_reads_observe_scheduler_completion_order():
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    )
    tasks = [bus.request_write(DMEM_BASE, 42, 4), bus.request_read(DMEM_BASE, 4)]
    for task in tasks:
        event = next(task)
        event.start(0)
        assert event.done(2)
        event = next(task)
        event.start(2)
        assert event.done(5)
    _finish(tasks[0])
    assert _finish(tasks[1]) == 42


def test_four_harts_share_bus_and_complete_in_the_same_cycle():
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    )
    imem = InstructionMemory(ImemConfig(size=64))
    imem.write(0, 0x0020A023, 4)  # SW x2, 0(x1)
    imem.write(4, 0x0000A183, 4)  # LW x3, 0(x1)
    harts = [Hart(HartConfig(hart_id=i, num_cores=4), imem, bus) for i in range(4)]
    for i, hart in enumerate(harts):
        hart.write_reg(1, DMEM_BASE + i * 4)
        hart.write_reg(2, i + 10)
    for pc, cycle in [(0, 10), (4, 20)]:
        tasks = [hart.step() for hart in harts]
        for task in tasks:
            finish_execute(task, cycle=cycle - 1)
            event = next(task)
            event.start(cycle)
            assert event.done(cycle + 2)
            event = next(task)
            event.start(cycle + 2)
            assert not event.done(cycle + 4)
            assert event.done(cycle + 5)
        assert all(hart.pc == pc and hart.read_reg(3) == 0 for hart in harts)
        if pc == 0:
            assert bus.peek(DMEM_BASE, 16) == 0
        for task in tasks:
            _finish(task)
        assert all(hart.pc == pc + 4 for hart in harts)
    assert [hart.read_reg(3) for hart in harts] == [10, 11, 12, 13]


def test_hart_bus_error_preserves_context_and_state():
    bus = Bus(
        BusConfig(latency=2), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    )
    imem = InstructionMemory(ImemConfig(size=64))
    imem.write(0, 0x0000A183, 4)  # LW x3, 0(x1), x1 points outside DMEM
    hart = Hart(HartConfig(hart_id=2), imem, bus)
    task = hart.step()
    finish_execute(task, cycle=0)
    event = next(task)
    event.start(1)
    assert event.done(3)
    with pytest.raises(IndexError, match="Hart 2, PC=.*out of range"):
        next(task)
    assert hart.pc == 0 and hart.read_reg(3) == 0


def test_stdout_bypasses_bus_and_memory_delays():
    bus = Bus(
        BusConfig(latency=20), DataMemory(DmemConfig(size=64, read_latency=30, write_latency=30))
    )
    imem = InstructionMemory(ImemConfig(size=64))
    imem.write(0, 0x73, 4)
    hart = Hart(HartConfig(), imem, bus)
    bus.dmem.write(DMEM_BASE, b"hi\n", 3, write_byte=True)
    for index, value in [(17, 64), (10, 1), (11, DMEM_BASE), (12, 3)]:
        hart.write_reg(index, value)
    task = hart.step()
    finish_execute(task)
    _finish(task)
    assert hart.pc == 4 and hart.read_reg(10) == 3
    assert hart.console.take_output_lines() == [(0, b"hi")]


def _run(task):
    cycle = 0
    while True:
        try:
            event = next(task)
        except StopIteration as completed:
            return completed.value
        event.start(cycle)
        cycle += event.required_cycles
        assert event.done(cycle)


def _finish(task):
    with pytest.raises(StopIteration) as completed:
        next(task)
    return completed.value.value
