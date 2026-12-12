"""Byte-local data, reservations, and concurrent access state."""

import pytest

from src.config.memory import DmemConfig, ImemConfig
from src.core.atomic import AtomicOperation
from src.core.memory_cell import MemoryCell
from src.memory.memory import DataMemory, InstructionMemory
from tests.helpers import run_task


@pytest.mark.parametrize("size", [16, 32, 64])
@pytest.mark.parametrize("memory_type", [InstructionMemory, DataMemory])
def test_each_byte_has_independent_data_and_state(size, memory_type):
    if memory_type is DataMemory:
        config = DmemConfig(size=size, base_address=0x1000, read_latency=3, write_latency=3)
    else:
        config = ImemConfig(size=size, base_address=0x1000)
    memory = memory_type(config)
    assert isinstance(memory._data, list)
    assert all(isinstance(cell, MemoryCell) for cell in memory._data)
    memory._data[0].state.reservations.update({0, 1})
    memory._data[0].state.locked = True
    memory._data[0].state.active_accesses = 2
    memory.write(0x1001, 0x12345678, 4)
    assert [cell.data for cell in memory._data[1:5]] == [0x78, 0x56, 0x34, 0x12]
    assert memory._data[0].state.reservations == {0, 1}
    for cell in memory._data[1:]:
        assert not cell.state.reservations
        assert not cell.state.locked
        assert cell.state.active_accesses == 0
    memory.reset()
    assert len(memory._data) == size
    for cell in memory._data:
        assert cell.data == 0
        assert not cell.state.reservations
        assert not cell.state.locked
        assert cell.state.active_accesses == 0


def test_write_updates_existing_cells_and_clears_only_written_reservations():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3, base_address=0))
    cells = memory._data[:]
    for cell in cells:
        cell.state.reservations.update({0, 1})
    memory.write(4, b"abcd", 4, write_byte=True)
    assert all(before is after for before, after in zip(cells, memory._data, strict=True))
    for index, cell in enumerate(cells):
        assert cell.state.reservations == (set() if 4 <= index < 8 else {0, 1})


def test_overlapping_ordinary_requests_keep_per_byte_counts_until_completion():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3, base_address=0))
    first = memory.request_read(4, 4)
    second = memory.request_write(6, 9, 4)
    next(first)
    next(second)
    assert [cell.state.active_accesses for cell in memory._data[4:10]] == [1, 1, 2, 2, 1, 1]
    atomic = memory.request_atomic(4, AtomicOperation.ADD, 1)
    assert "wait for range" in next(atomic).message
    first.close()
    assert [cell.state.active_accesses for cell in memory._data[4:10]] == [0, 0, 1, 1, 1, 1]
    assert "wait for range" in next(atomic).message
    run_task(second)
    run_task(atomic)
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


def test_waiting_atomic_does_not_lock_a_partial_range():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3, base_address=0x1000))
    owner = memory.request_atomic(0x1004, AtomicOperation.ADD, 1)
    next(owner)
    waiter = memory.request_atomic(0x1002, AtomicOperation.ADD, 2)
    assert "wait for range" in next(waiter).message
    assert [cell.state.locked for cell in memory._data] == [4 <= i < 8 for i in range(16)]
    assert run_task(memory.request_read(0x1002, 2)) == 0
    waiter.close()
    assert all(cell.state.locked for cell in memory._data[4:8])
    owner.close()
    assert all(not cell.state.locked for cell in memory._data)


def test_reservation_does_not_block_requests_and_atomic_clears_it_on_commit():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3, base_address=0))
    for cell in memory._data[4:8]:
        cell.state.reservations.update({0, 1})
    assert run_task(memory.request_read(4, 4)) == 0
    atomic = memory.request_atomic(4, AtomicOperation.ADD, 1)
    assert "atomic" in next(atomic).message
    assert all(cell.state.reservations == {0, 1} for cell in memory._data[4:8])
    assert run_task(atomic) == 0
    assert all(not cell.state.reservations and not cell.state.locked for cell in memory._data[4:8])
