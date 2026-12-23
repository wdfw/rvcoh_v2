"""Cache data, timing, random replacement and write-back completion boundaries."""

from dataclasses import replace
from random import Random

import pytest

from src.bus.bus import Bus
from src.cache.cache import Cache
from src.cache.replacement_policy import RandomReplacementPolicy, ReplacementPolicy
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.event import Event, EventComponent
from src.memory.memory import DMEM_BASE, DataMemory


def make_cache(size=64, line_size_bytes=16, associativity=2, latency=1, base=DMEM_BASE):
    memory = DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3, base_address=base))
    bus = Bus(BusConfig(latency=2), memory)
    cache = Cache(CacheConfig(size, line_size_bytes, associativity, lookup_latency=latency), bus)
    return cache, memory


def test_address_fields_select_one_set_and_reconstruct_memory_block():
    cache, _ = make_cache(size=1024, line_size_bytes=16, associativity=2)
    first = DMEM_BASE + 0x24
    second = first + 512
    assert cache.decode_address(first) == (0x400000, 2, 4)
    assert cache.decode_address(second) == (0x400001, 2, 4)
    run(cache.request_read(first, 4))
    run(cache.request_read(second, 4))
    for way, address in enumerate((first, second)):
        line = cache.lookup_line(address)
        assert line is cache.sets[2][way]
        assert cache.block_address(2, line) == address - 4
    assert sum(line.valid for ways in cache.sets for line in ways) == 2


@pytest.mark.parametrize("geometry", [(16, 4, 1), (64, 16, 2), (128, 32, 4)])
@pytest.mark.parametrize("latency", [0, 1, 3])
def test_read_miss_fills_whole_line_and_hit_only_waits_for_cache(geometry, latency):
    cache, memory = make_cache(*geometry, latency=latency)
    payload = bytes(range(cache.config.line_size_bytes))
    memory.write(DMEM_BASE, payload, len(payload), write_byte=True)
    value, events = run(cache.request_read(DMEM_BASE + 1, 1))
    assert value == 1
    assert [e.required_cycles for e in events] == [latency, 2, 3]
    assert events[0].message.startswith("Cache read miss")
    assert type(events[0]) is Event and events[0].component is EventComponent.CACHE
    line = cache.lookup_line(DMEM_BASE)
    assert line.valid and not line.dirty and line.data == payload
    value, events = run(cache.request_read(DMEM_BASE, 4))
    assert value == 0x03020100
    assert len(events) == 1 and events[0].required_cycles == latency
    assert events[0].message.startswith("Cache read hit")
    assert type(events[0]) is Event and events[0].component is EventComponent.CACHE


@pytest.mark.parametrize("size,value", [(1, -1), (2, 0x12345), (4, 0x123456789)])
def test_write_allocate_preserves_other_bytes_and_defers_memory_write(size, value):
    cache, memory = make_cache()
    memory.write(DMEM_BASE, b"\xaa" * 16, 16, write_byte=True)
    _, events = run(cache.request_write(DMEM_BASE + 4, value, size))
    expected = bytearray(b"\xaa" * 16)
    expected[4 : 4 + size] = (value & ((1 << (size * 8)) - 1)).to_bytes(size, "little")
    assert len(events) == 3
    assert cache.lookup_line(DMEM_BASE).data == expected
    assert cache.lookup_line(DMEM_BASE).dirty
    assert memory.peek(DMEM_BASE, 16, read_byte=True) == b"\xaa" * 16
    assert cache.peek(DMEM_BASE, 16, read_byte=True) == expected
    _, events = run(cache.flush())
    assert [e.required_cycles for e in events] == [2, 3]
    assert memory.peek(DMEM_BASE, 16, read_byte=True) == expected
    assert cache.lookup_line(DMEM_BASE).valid and not cache.lookup_line(DMEM_BASE).dirty
    assert run(cache.flush())[1] == []


def test_hit_store_waits_until_lookup_event_completes():
    cache, memory = make_cache(latency=3)
    run(cache.request_read(DMEM_BASE, 4))
    line = cache.lookup_line(DMEM_BASE)
    task = cache.request_write(DMEM_BASE + 1, b"hi", 2, write_byte=True)
    event = next(task)
    event.start(5)
    assert not event.done(7)
    assert line.data == bytes(16) and not line.dirty
    assert event.done(8)
    with pytest.raises(StopIteration):
        next(task)
    assert line.data[1:3] == b"hi" and line.dirty
    assert memory.peek(DMEM_BASE, 4) == 0


@pytest.mark.parametrize("base", [0x1000, DMEM_BASE])
def test_dirty_eviction_writes_back_before_fill(base):
    cache, memory = make_cache(size=16, associativity=1, base=base)
    run(cache.request_write(base + 4, 42, 4))
    victim = cache.lookup_line(base)
    task = cache.request_read(base + 16, 4)
    for cycle, duration in [(0, 1), (1, 2), (3, 3)]:
        event = next(task)
        event.start(cycle)
        assert event.required_cycles == duration and event.done(cycle + duration)
    assert memory.peek(base + 4, 4) == 0 and victim.dirty
    fill_bus = next(task)
    assert memory.peek(base + 4, 4) == 42 and not victim.dirty
    assert cache.lookup_line(base + 16).is_miss()
    fill_bus.start(6)
    assert fill_bus.done(8)
    fill_memory = next(task)
    fill_memory.start(8)
    assert cache.lookup_line(base) is victim
    assert fill_memory.done(11)
    with pytest.raises(StopIteration) as result:
        next(task)
    assert result.value.value == 0
    assert cache.lookup_line(base).is_miss() and cache.lookup_line(base + 16) is victim
    assert not victim.dirty


def test_invalid_way_first_then_random_victim_without_hit_updates():
    cache, memory = make_cache(size=64, line_size_bytes=16, associativity=4)
    cache = Cache(
        replace(cache.config, replacement="RANDOM"),
        cache.bus,
        replacement_policy=RandomReplacementPolicy(7),
    )
    for way in range(4):
        run(cache.request_read(DMEM_BASE + way * 16, 4))
        assert cache.lookup_line(DMEM_BASE + way * 16) is cache.sets[0][way]
    run(cache.request_read(DMEM_BASE, 4))
    cache.peek(DMEM_BASE, 4)
    expected_way = Random(7).randrange(4)
    _, events = run(cache.request_read(DMEM_BASE + 64, 4))
    assert cache.lookup_line(DMEM_BASE + 64) is cache.sets[0][expected_way]
    assert cache.lookup_line(DMEM_BASE + expected_way * 16).is_miss()
    assert [e.message.split()[0] for e in events] == ["Cache", "Bus", "DMEM"]
    assert all("write" not in e.message for e in events)


def test_reset_discards_lines_and_replays_victim_choices():
    cache, memory = make_cache(size=32, associativity=2)
    histories = []
    for _ in range(2):
        history = []
        for i in range(10):
            run(cache.request_write(DMEM_BASE + 16 * i, i, 4))
            history.append([line.tag for line in cache.sets[0]])
        histories.append(history)
        cache.reset()
        assert all(not line.valid and not line.dirty for line in cache.sets[0])
        assert all(line.data == bytes(16) for line in cache.sets[0])
    assert histories[0] == histories[1]


def test_peek_spans_dirty_cached_and_uncached_lines_without_filling():
    cache, memory = make_cache()
    memory.write(DMEM_BASE, bytes(range(48)), 48, write_byte=True)
    run(cache.request_write(DMEM_BASE + 14, b"xy", 2, write_byte=True))
    assert cache.peek(DMEM_BASE + 14, 5, read_byte=True) == b"xy\x10\x11\x12"
    assert cache.lookup_line(DMEM_BASE + 16).is_miss()
    assert memory.peek(DMEM_BASE + 14, 2, read_byte=True) == b"\x0e\x0f"


@pytest.mark.parametrize("phase", ["lookup", "writeback", "fill"])
def test_cancel_dirty_eviction_preserves_original_line(phase):
    cache, memory = make_cache(size=16, associativity=1)
    run(cache.request_write(DMEM_BASE, 99, 4))
    task = cache.request_read(DMEM_BASE + 16, 4)
    event = next(task)
    cycle = 0
    count = {"lookup": 0, "writeback": 2, "fill": 4}[phase]
    for _ in range(count):
        event.start(cycle)
        cycle += event.required_cycles
        assert event.done(cycle)
        event = next(task)
    task.close()
    assert cache.peek(DMEM_BASE, 4) == 99
    assert cache.lookup_line(DMEM_BASE + 16).is_miss()
    assert cache.lookup_line(DMEM_BASE).dirty == (phase != "fill")
    assert memory.peek(DMEM_BASE, 4) == (99 if phase == "fill" else 0)


@pytest.mark.parametrize(
    "address,size,error",
    [
        (DMEM_BASE - 1, 1, IndexError),
        (DMEM_BASE + 4096, 1, IndexError),
        (DMEM_BASE, 0, ValueError),
        (DMEM_BASE + 15, 2, ValueError),
    ],
)
def test_invalid_access_fails_before_any_event(address, size, error):
    cache, memory = make_cache()
    with pytest.raises(error):
        next(cache.request_read(address, size))
    assert all(not line.valid for lines in cache.sets for line in lines)


def test_injected_replacement_policy_is_used_and_reset():
    memory = DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3))
    bus = Bus(BusConfig(), memory)
    policy = RandomReplacementPolicy(seed=99)
    cache = Cache(
        CacheConfig(capacity_bytes=64, line_size_bytes=16, associativity=4),
        bus,
        hart_id=2,
        replacement_policy=policy,
    )
    assert cache.replacement_policy is policy
    expected_way = Random(99).randrange(4)
    for _ in range(2):
        for i in range(5):
            run(cache.request_read(DMEM_BASE + i * 16, 4))
        assert cache.lookup_line(DMEM_BASE + 64) is cache.sets[0][expected_way]
        cache.reset()


def test_cache_accepts_a_different_replacement_policy():
    class LastWayPolicy(ReplacementPolicy):
        def reset(self):
            self.choices = []

        def choose_victim(self, num_ways, *, set_index=0):
            self.choices.append(num_ways)
            return num_ways - 1

    policy = LastWayPolicy()
    cache = Cache(
        CacheConfig(capacity_bytes=32, line_size_bytes=16, associativity=2),
        Bus(BusConfig(), DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3))),
        replacement_policy=policy,
    )
    for _ in range(2):
        assert policy.choices == []
        for offset in (0, 16, 32):
            run(cache.request_read(DMEM_BASE + offset, 4))
        assert policy.choices == [2]
        assert cache.lookup_line(DMEM_BASE + 32) is cache.sets[0][1]
        cache.reset()


def run(task):
    cycle, events = 0, []
    while True:
        try:
            event = next(task)
        except StopIteration as result:
            return result.value, events
        event.start(cycle)
        cycle += event.required_cycles
        assert event.done(cycle)
        events.append(event)
