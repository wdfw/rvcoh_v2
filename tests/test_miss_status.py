"""Miss status describes accesses, independently of residency and MSI state."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import MSICoherentProtocol
from src.cache.replacement_policy import RandomReplacementPolicy
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.cache import (
    CacheLine,
    CoherentCacheLine,
    MissStatus,
)
from src.core.event import Event, EventComponent
from src.memory.memory import DMEM_BASE, DataMemory
from tests.test_cache import run


@pytest.mark.parametrize("line_type", [CacheLine, CoherentCacheLine])
@pytest.mark.parametrize("status", list(MissStatus))
def test_line_reports_whether_recorded_access_missed(line_type, status):
    line = line_type(bytearray(16), miss_state=status)
    assert line.is_miss() is status.is_miss() is (status is not MissStatus.NO_MISS)
    assert line.is_hit() is status.is_hit() is (status is MissStatus.NO_MISS)
    assert line.is_hit() is not line.is_miss()


@pytest.mark.parametrize("cache_type,bus_type", [(Cache, Bus), (CoherentCache, SnoopBus)])
def test_miss_then_hit_debug_flush_and_reset(cache_type, bus_type):
    kwargs = {"protocol": MSICoherentProtocol()} if bus_type is SnoopBus else {}
    bus = bus_type(
        BusConfig(), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)), **kwargs
    )
    cache = cache_type(CacheConfig(capacity_bytes=16, associativity=1), bus, **kwargs)
    assert cache.sets[0][0].is_miss()
    _, events = run(cache.request_write(DMEM_BASE, 42, 4))
    line = cache.sets[0][0]
    assert line.valid and line.is_miss()
    assert line.miss_state is MissStatus.UNCLASSIFIED
    assert cache.peek(DMEM_BASE, 4) == 42
    run(cache.flush())
    assert line.is_hit()
    value, _ = run(cache.request_read(DMEM_BASE, 4))
    assert value == 42 and not line.is_miss()
    assert line.miss_state is MissStatus.NO_MISS
    assert type(events[0]) is Event and events[0].component is EventComponent.CACHE
    run(cache.request_read(DMEM_BASE + 16, 4))
    assert line.is_miss()  # 同一個 way 被替換後，記錄新 block 的存取結果
    cache.reset()
    assert cache.sets[0][0].is_miss()


def test_coherent_upgrade_is_hit_but_invalidated_data_needs_refill():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(
        BusConfig(),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    first, second = [
        CoherentCache(CacheConfig(), bus, protocol=protocol, hart_id=i) for i in range(2)
    ]
    run(first.request_read(DMEM_BASE, 4))
    line = first.lookup_line(DMEM_BASE)
    run(first.request_write(DMEM_BASE, 42, 4))
    assert not line.is_miss()  # Shared 升級為 Modified，不是資料 miss
    run(second.request_write(DMEM_BASE, 99, 4))
    assert not line.valid  # 查詢結果與 coherence 有效性獨立
    assert first.lookup_line(DMEM_BASE).is_miss()
    value, _ = run(first.request_read(DMEM_BASE, 4))
    assert value == 99 and line.is_miss()


def test_hit_invalidated_during_lookup_wait_records_actual_refill():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(
        BusConfig(),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    first, second = [
        CoherentCache(CacheConfig(latency=2), bus, protocol=protocol, hart_id=i) for i in range(2)
    ]
    run(first.request_read(DMEM_BASE, 4))
    task = first.request_read(DMEM_BASE, 4)
    event = next(task)
    assert type(event) is Event and event.component is EventComponent.CACHE
    event.start(0)
    run(second.request_write(DMEM_BASE, 99, 4))
    assert event.done(2)
    assert run(task)[0] == 99
    assert first.sets[0][0].is_miss()
    assert first.lookup_line(DMEM_BASE).is_hit()
    assert not hasattr(event, "miss_status")


@pytest.mark.parametrize("cache_type,bus_type", [(Cache, Bus), (CoherentCache, SnoopBus)])
def test_miss_lookup_returns_detached_line_without_changing_victim_sequence(cache_type, bus_type):
    kwargs = {"protocol": MSICoherentProtocol()} if bus_type is SnoopBus else {}
    caches = [
        cache_type(
            CacheConfig(capacity_bytes=32, associativity=2),
            bus_type(
                BusConfig(),
                DataMemory(DmemConfig(size=256, read_latency=3, write_latency=3)),
                **kwargs,
            ),
            replacement_policy=RandomReplacementPolicy(7),
            **kwargs,
        )
        for _ in range(2)
    ]
    for cache in caches:
        for offset in (0, 16):
            run(cache.request_write(DMEM_BASE + offset, offset + 1, 4))

    first = caches[0]
    before = [(line.tag, bytes(line.data), line.dirty) for line in first.sets[0]]
    for offset in (32, 48, 64, 80):
        result = first.lookup_line(DMEM_BASE + offset)
        assert type(result) is first._line_type
        assert result.is_miss() and not result.is_hit() and not result.valid
        assert not result.data
        assert all(result is not stored for stored in first.sets[0])
        result.data.extend(b"not cached")
        assert first.peek(DMEM_BASE + offset, 4) == 0
    assert [(line.tag, bytes(line.data), line.dirty) for line in first.sets[0]] == before

    for offset in range(32, 160, 16):
        for cache in caches:
            run(cache.request_read(DMEM_BASE + offset, 4))
        assert [line.tag for line in caches[0].sets[0]] == [line.tag for line in caches[1].sets[0]]
