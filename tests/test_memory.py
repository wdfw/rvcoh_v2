"""Storage and deferred-access tests for the local simplified memories."""

import pytest

from src.config import DISPLAY_CONFIG
from src.config.memory import DmemConfig, ImemConfig
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory, Memory


@pytest.mark.parametrize("size", [16, 64, 256])
@pytest.mark.parametrize("memory_type", [Memory, InstructionMemory, DataMemory])
def test_reset_clears_storage_and_preserves_configuration(size, memory_type):
    if memory_type is DataMemory:
        config = DmemConfig(size=size, base_address=0x1000, read_latency=3, write_latency=3)
        memory = memory_type(config)
    elif memory_type is InstructionMemory:
        config = ImemConfig(size=size, base_address=0x1000)
        memory = memory_type(config)
    else:
        memory = memory_type(size=size, base_address=0x1000)
    memory.write(0x1000, b"\xff" * size, size, write_byte=True)
    memory.reset()
    assert memory.peek(0x1000, size, read_byte=True) == bytes(size)
    assert len(memory) == size
    assert memory.end_address == 0x1000 + size
    if memory_type is not Memory:
        assert memory.config is config
    if memory_type is DataMemory:
        assert memory.read_latency == memory.write_latency == 3
    memory.reset()
    memory.write(0x1000 + size - 4, 42, 4)
    assert memory.peek(0x1000 + size - 4, 4) == 42


@pytest.mark.parametrize("size", [16, 64, 256])
def test_separate_storage_with_shared_operations(size):
    imem = InstructionMemory(ImemConfig(size=size))
    dmem = DataMemory(DmemConfig(size=size, read_latency=3, write_latency=3))
    assert isinstance(imem, Memory)
    assert isinstance(dmem, Memory)
    assert len(imem) == size
    assert len(dmem) == size
    assert not hasattr(imem, "base_address")
    assert not hasattr(dmem, "size")
    imem.write(0, 0x00A00093, 4)
    assert imem.peek(0, 4) == 0x00A00093
    assert dmem.peek(DMEM_BASE, 4) == 0
    assert dmem.end_address == DMEM_BASE + size


def test_peek_reads_immediately_without_changing_cell_state():
    memory = DataMemory(DmemConfig(size=16, read_latency=20, write_latency=20))
    memory.write(DMEM_BASE, 0x12345678, 4)
    state = memory._data[0].state
    state.locked = True
    state.active_accesses = 2
    state.reservations.add(3)
    assert memory.peek(DMEM_BASE, 4) == 0x12345678
    assert memory.peek(DMEM_BASE, 4, read_byte=True) == b"\x78\x56\x34\x12"
    assert state.locked and state.active_accesses == 2 and state.reservations == {3}
    assert not hasattr(memory, "read") and not hasattr(memory, "debug_read")


@pytest.mark.parametrize("size", [1, 2, 4])
@pytest.mark.parametrize("value", [0x12345678, -1, 0x100000001])
def test_little_endian_and_truncation(size, value):
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    memory.write(DMEM_BASE, value, size)
    expected = value & ((1 << (8 * size)) - 1)
    assert memory.peek(DMEM_BASE, size) == expected
    assert memory.peek(DMEM_BASE, size, read_byte=True) == expected.to_bytes(size, "little")


def test_byte_blocks_custom_base_and_last_byte():
    memory = InstructionMemory(ImemConfig(size=32, base_address=0x1000))
    data = bytes(range(16))
    memory.write(0x1010, data, 16, write_byte=True)
    assert memory.peek(0x1010, 16, read_byte=True) == data
    assert memory.peek(0x101F, 1) == 15
    memory.write(0x1001, 0x1234, 2)  # CPU, not raw memory, enforces alignment.
    assert memory.peek(0x1001, 2) == 0x1234


@pytest.mark.parametrize("address,size", [(DMEM_BASE - 1, 1), (DMEM_BASE + 15, 2)])
def test_out_of_range_does_not_modify_storage(address, size):
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    before = memory.peek(DMEM_BASE, 16, read_byte=True)
    with pytest.raises(IndexError):
        memory.write(address, -1, size)
    with pytest.raises(IndexError):
        memory.peek(address, size)
    with pytest.raises(IndexError):
        memory.write(address, bytes(size), size, write_byte=True)
    with pytest.raises(IndexError):
        next(memory.request_read(address, size))
    with pytest.raises(IndexError):
        next(memory.request_write(address, 1, size))
    assert memory.peek(DMEM_BASE, 16, read_byte=True) == before


@pytest.mark.parametrize("size", [0, -1])
def test_invalid_access_size(size):
    memory = Memory(0, 16)
    with pytest.raises(ValueError):
        memory.peek(0, size)
    with pytest.raises(ValueError):
        memory.write(0, 0, size)


@pytest.mark.parametrize("latency", [1, 3, 20])
def test_deferred_read_uses_completion_value(latency):
    memory = DataMemory(DmemConfig(size=16, read_latency=latency, write_latency=latency))
    memory.write(DMEM_BASE, 1, 4)
    task = memory.request_read(DMEM_BASE, 4)
    event = next(task)
    assert event.start_cycle is None
    event.start(5)
    assert event.start_cycle == 5
    assert event.required_cycles == latency
    assert event.completed_cycle is None
    memory.write(DMEM_BASE, 2, 4)
    event.done(5 + latency)
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value == 2


def test_deferred_write_returns_after_storage_changes():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    task = memory.request_write(DMEM_BASE, 42, 4)
    event = next(task)
    event.start(5)
    assert event.required_cycles == 3
    assert memory.peek(DMEM_BASE, 4) == 0
    event.done(8)
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value is None
    assert memory.peek(DMEM_BASE, 4) == 42


def test_yield_from_returns_through_component_chain():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    trace = []

    def bus_read():
        value = yield from memory.request_read(DMEM_BASE, 4)
        trace.append("bus complete")
        return value

    def cache_read():
        value = yield from bus_read()
        trace.append("cache fill")
        return value

    def cpu_load():
        value = yield from cache_read()
        trace.append(("CPU write-back", value))

    task = cpu_load()
    event = next(task)
    event.start(5)
    assert trace == []
    memory.write(DMEM_BASE, 42, 4)
    event.done(8)
    with pytest.raises(StopIteration):
        next(task)
    assert trace == ["bus complete", "cache fill", ("CPU write-back", 42)]


def test_system_sets_cycles_for_sequential_requests():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))

    def transfer():
        yield from memory.request_write(DMEM_BASE, 42, 4)
        return (yield from memory.request_read(DMEM_BASE, 4))

    task = transfer()
    first = next(task)
    first.start(5)
    first.done(first.start_cycle + first.required_cycles)
    second = next(task)
    assert memory.peek(DMEM_BASE, 4) == 42
    assert second.start_cycle is None
    second.start(first.completed_cycle)
    assert second.start_cycle == 8
    assert second.completed_cycle is None
    second.done(second.start_cycle + second.required_cycles)
    assert second.completed_cycle == 11
    with pytest.raises(StopIteration) as completed:
        next(task)
    assert completed.value.value == 42


def test_closing_waiting_write_has_no_side_effect():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    task = memory.request_write(DMEM_BASE, 42, 4)
    next(task)
    task.close()
    assert memory.peek(DMEM_BASE, 4) == 0


@pytest.mark.parametrize("spec,expected", [("08x", "0x000000ab"), ("04X", "0x00AB")])
def test_memory_messages_use_display_config(monkeypatch, spec, expected):
    monkeypatch.setattr(DISPLAY_CONFIG, "address_format", spec)
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3, base_address=0xAB))
    read = memory.request_read(0xAB, 4)
    write = memory.request_write(0xAB, 42, 4)
    assert next(read).message == f"DMEM read {expected}, size=4"
    assert next(write).message == f"DMEM write {expected}, size=4"
    read.close()
    write.close()
    with pytest.raises(IndexError) as error:
        memory.peek(0xAB, 17)
    assert str(error.value) == f"memory access out of range: {expected}, size=17"


def test_byte_read_returns_independent_snapshot():
    memory = Memory(0, 16)
    memory.write(0, b"abcd", 4, write_byte=True)
    data = memory.peek(0, 4, read_byte=True)
    assert isinstance(data, bytes)
    memory.write(0, 0, 4)
    assert data == b"abcd"


@pytest.mark.parametrize("data", [b"ab", b"abcde"])
def test_byte_write_length_must_match_size(data):
    memory = Memory(0, 16)
    with pytest.raises(ValueError):
        memory.write(0, data, 4, write_byte=True)
    assert len(memory) == 16
    assert memory.peek(0, 16, read_byte=True) == bytes(16)


def test_byte_flags_are_keyword_only():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    with pytest.raises(TypeError):
        memory.peek(DMEM_BASE, 4, True)
    with pytest.raises(TypeError):
        memory.write(DMEM_BASE, b"abcd", 4, True)
    with pytest.raises(TypeError):
        memory.request_read(DMEM_BASE, 4, True)
    with pytest.raises(TypeError):
        memory.request_write(DMEM_BASE, b"abcd", 4, True)


def test_deferred_byte_access():
    memory = DataMemory(DmemConfig(size=16, read_latency=3, write_latency=3))
    write = memory.request_write(DMEM_BASE, b"abcd", 4, write_byte=True)
    event = next(write)
    event.start(5)
    assert memory.peek(DMEM_BASE, 4, read_byte=True) == bytes(4)
    assert event.done(8)
    with pytest.raises(StopIteration):
        next(write)
    assert memory.peek(DMEM_BASE, 4, read_byte=True) == b"abcd"
    read = memory.request_read(DMEM_BASE, 4, read_byte=True)
    event = next(read)
    event.start(8)
    memory.write(DMEM_BASE, b"efgh", 4, write_byte=True)
    assert event.done(11)
    with pytest.raises(StopIteration) as completed:
        next(read)
    assert completed.value.value == b"efgh"
