"""Atomic results, overlapping range exclusion and request cleanup."""

from inspect import signature

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import MSICoherentProtocol
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.atomic import AtomicOperation as Op
from src.core.memory_port import MemoryPort
from src.memory.memory import DataMemory
from tests.helpers import run_task


@pytest.mark.parametrize("latency", [0, 3])
@pytest.mark.parametrize("size", [1, 2, 4])
@pytest.mark.parametrize(
    "operation,expected",
    [
        (Op.SWAP, 2),
        (Op.ADD, 1),
        (Op.XOR, -3),
        (Op.AND, 2),
        (Op.OR, -1),
        (Op.MIN, -1),
        (Op.MAX, 2),
        (Op.MINU, 2),
        (Op.MAXU, -1),
    ],
)
def test_atomic_returns_old_and_commits_after_latency(operation, expected, size, latency):
    memory = DataMemory(
        DmemConfig(size=32, read_latency=latency, write_latency=latency, base_address=0)
    )
    mask = (1 << (size * 8)) - 1
    memory.write(4, -1, size)
    task = memory.request_atomic(4, operation, 2, size)
    event = next(task)
    event.start(7)
    assert event.required_cycles == 2 * latency
    assert memory.peek(4, size) == mask
    assert event.done(7 + 2 * latency)
    assert run_task(task) == mask
    assert memory.peek(4, size) == expected & mask
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


@pytest.mark.parametrize("operation", list(Op))
def test_two_atomic_requests_are_serialized(operation):
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    first = memory.request_atomic(4, Op.ADD, 1)
    second = memory.request_atomic(4, operation, 2)
    assert "atomic" in next(first).message
    assert "wait for range" in next(second).message
    assert run_task(first) == 0
    assert run_task(second) == 1
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


@pytest.mark.parametrize(
    "address,size,overlaps",
    [(0, 4, False), (3, 2, True), (4, 4, True), (6, 1, True), (7, 2, True), (8, 4, False)],
)
@pytest.mark.parametrize("write", [False, True])
def test_atomic_blocks_only_overlapping_timed_access(address, size, overlaps, write):
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    atomic = memory.request_atomic(4, Op.ADD, 1)
    next(atomic)
    other = memory.request_write(address, 42, size) if write else memory.request_read(address, size)
    event = next(other)
    assert ("wait for range" in event.message) == overlaps
    run_task(atomic)
    run_task(other)
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


@pytest.mark.parametrize("write", [False, True])
def test_atomic_waits_for_already_in_flight_ordinary_access(write):
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    prior = memory.request_write(4, 8, 4) if write else memory.request_read(4, 4)
    next(prior)
    atomic = memory.request_atomic(4, Op.ADD, 1)
    assert "wait for range" in next(atomic).message
    run_task(prior)
    assert run_task(atomic) == (8 if write else 0)


def test_ordinary_overlapping_accesses_remain_concurrent():
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    reads = [memory.request_read(4, 4) for _ in range(2)]
    write = memory.request_write(4, 9, 4)
    for task in [*reads, write]:
        assert "wait for range" not in next(task).message
    reads[0].close()
    run_task(write)
    assert run_task(reads[1]) == 9
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


def test_cancel_owner_or_waiter_releases_only_owned_range():
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    owner = memory.request_atomic(4, Op.ADD, 1)
    next(owner)
    waiter = memory.request_atomic(4, Op.ADD, 2)
    next(waiter)
    waiter.close()
    assert [cell.state.locked for cell in memory._data] == [4 <= i < 8 for i in range(32)]
    owner.close()
    assert memory.peek(4, 4) == 0
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)
    assert run_task(memory.request_atomic(4, Op.ADD, 3)) == 0
    memory.reset()
    assert memory.peek(4, 4) == 0
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


def test_operation_error_releases_range_without_store():
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    with pytest.raises(ValueError, match="unsupported atomic operation"):
        run_task(memory.request_atomic(4, "unsupported", 1))
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)
    assert memory.peek(4, 4) == 0


@pytest.mark.parametrize(
    "address,size,error", [(-1, 4, IndexError), (30, 4, IndexError), (4, 0, ValueError)]
)
def test_invalid_range_fails_before_lock_or_event(address, size, error):
    memory = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    with pytest.raises(error):
        next(memory.request_atomic(address, Op.ADD, 1, size))
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


def test_port_signature_and_forwarding_cache_snooping():
    assert signature(DataMemory.request_atomic) == signature(MemoryPort.request_atomic)
    bus = Bus(
        BusConfig(),
        DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3, base_address=0)),
    )
    protocol = MSICoherentProtocol()
    snoop = SnoopBus(BusConfig(), bus.dmem, protocol=protocol)
    for port in [
        Cache(CacheConfig(), bus),
        snoop,
        CoherentCache(CacheConfig(), snoop, protocol=protocol),
    ]:
        old = bus.dmem.peek(0, 4)
        assert run_task(port.request_atomic(0, Op.ADD, 1)) == old
        assert bus.dmem.peek(0, 4) == old + 1


@pytest.mark.parametrize("bus_latency", [0, 2])
@pytest.mark.parametrize("memory_latency", [0, 3])
def test_bus_forwards_atomic_and_returns_old_value(bus_latency, memory_latency):
    memory = DataMemory(
        DmemConfig(
            size=64, read_latency=memory_latency, write_latency=memory_latency, base_address=0
        )
    )
    memory.write(4, 9, 4)
    bus = Bus(BusConfig(latency=bus_latency), memory)
    task = bus.request_atomic(4, Op.ADD, 5)
    cycle, waits = 0, []
    while True:
        try:
            event = next(task)
        except StopIteration as completed:
            assert completed.value == 9
            break
        assert memory.peek(4, 4) == 9
        event.start(cycle)
        cycle += event.required_cycles
        assert event.done(cycle)
        waits.append(event.message.split()[0])
    assert cycle == bus_latency + 2 * memory_latency
    assert waits == (["Bus", "DMEM"] if bus_latency else ["DMEM"])
    assert memory.peek(4, 4) == 14
