"""Ordinary and coherent caches share storage operations but use distinct buses."""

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
    CacheState,
    CoherentCacheLine,
)
from src.memory.memory import DMEM_BASE, DataMemory
from tests.test_cache import run


def test_coherent_cache_inherits_common_operations():
    assert issubclass(CoherentCache, Cache)
    assert CoherentCache.request_read is Cache.request_read
    assert CoherentCache.request_write is Cache.request_write
    assert CoherentCache.peek is Cache.peek
    assert CoherentCache.reset is Cache.reset
    assert CoherentCache.flush is not Cache.flush
    assert CoherentCache.write_back_line is Cache.write_back_line


def test_cancel_flush_releases_line_without_committing_writeback():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(
        BusConfig(latency=2),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    cache = CoherentCache(CacheConfig(), bus, protocol=protocol)
    run(cache.request_write(DMEM_BASE, 42, 4))
    task = cache.flush()
    next(task)
    assert bus.busy_lines == {DMEM_BASE}
    task.close()
    assert not bus.busy_lines
    assert cache.lookup_line(DMEM_BASE).dirty
    assert bus.dmem.peek(DMEM_BASE, 4) == 0
    run(cache.flush())
    assert bus.dmem.peek(DMEM_BASE, 4) == 42
    assert not cache.lookup_line(DMEM_BASE).dirty


def test_flush_rechecks_dirty_after_waiting_for_snoop():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(
        BusConfig(latency=2),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    owner, reader = [
        CoherentCache(CacheConfig(), bus, protocol=protocol, hart_id=i) for i in range(2)
    ]
    run(owner.request_write(DMEM_BASE, 42, 4))
    task = reader.request_read(DMEM_BASE, 4)
    next(task)  # Cache lookup
    next(task)  # BusRd 持有 line 使用權
    flush = owner.flush()
    assert "wait for cache line" in next(flush).message
    assert run(task)[0] == 42  # snoop 已寫回並將 owner 降為 Shared
    _, events = run(flush)
    assert not events  # 不重複寫回 clean line
    assert not bus.busy_lines


@pytest.mark.parametrize(
    "state,valid,dirty",
    [
        (CacheState.MODIFIED, True, True),
        (CacheState.OWNED, True, True),
        (CacheState.EXCLUSIVE, True, False),
        (CacheState.SHARED, True, False),
        (CacheState.INVALID, False, False),
    ],
)
def test_coherent_line_stores_state_and_derives_flags(state, valid, dirty):
    line = CoherentCacheLine(bytearray(16), coherence_state=state)
    assert vars(line)["coherence_state"] is state
    assert "valid" not in vars(line) and "dirty" not in vars(line)
    assert line.valid is valid and line.dirty is dirty
    assert line.coherence_state is state
    with pytest.raises(AttributeError):
        line.dirty = not dirty
    with pytest.raises(AttributeError):
        line.valid = not valid
    line.coherence_state = CacheState.INVALID
    assert not line.valid and not line.dirty


def test_explicit_states_with_identical_flags_are_distinct():
    shared = CoherentCacheLine(bytearray(16), coherence_state=CacheState.SHARED)
    exclusive = CoherentCacheLine(bytearray(16), coherence_state=CacheState.EXCLUSIVE)
    modified = CoherentCacheLine(bytearray(16), coherence_state=CacheState.MODIFIED)
    owned = CoherentCacheLine(bytearray(16), coherence_state=CacheState.OWNED)
    assert shared != exclusive and modified != owned


def test_ordinary_caches_do_not_snoop_or_register_with_bus():
    bus = Bus(BusConfig(), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)))
    caches = [Cache(CacheConfig(capacity_bytes=32), bus, hart_id=i) for i in range(2)]
    for i, cache in enumerate(caches):
        run(cache.request_write(DMEM_BASE, i + 7, 4))
        assert not hasattr(cache, "protocol")
        assert type(cache.lookup_line(DMEM_BASE)) is CacheLine
        assert not hasattr(cache.lookup_line(DMEM_BASE), "coherence_state")
    assert [run(c.request_read(DMEM_BASE, 4))[0] for c in caches] == [7, 8]
    assert bus.dmem.peek(DMEM_BASE, 4) == 0
    assert not hasattr(bus, "caches") and not hasattr(bus, "busy_lines")


@pytest.mark.parametrize("cache_type,bus_type", [(Cache, Bus), (CoherentCache, SnoopBus)])
def test_shared_writeback_eviction_flush_and_reset(cache_type, bus_type):
    kwargs = {"protocol": MSICoherentProtocol()} if bus_type is SnoopBus else {}
    bus = bus_type(
        BusConfig(latency=2),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        **kwargs,
    )
    policy = RandomReplacementPolicy(9)
    cache = cache_type(
        CacheConfig(capacity_bytes=16, associativity=1), bus, replacement_policy=policy, **kwargs
    )
    assert cache.replacement_policy is policy
    for _ in range(2):
        run(cache.request_write(DMEM_BASE, 42, 4))
        _, events = run(cache.request_write(DMEM_BASE + 16, 99, 4))
        assert sum(e.required_cycles for e in events) == 10
        assert cache.lookup_line(DMEM_BASE).is_miss()
        assert bus.dmem.peek(DMEM_BASE, 4) == 42
        assert cache.lookup_line(DMEM_BASE + 16).dirty
        run(cache.flush())
        assert bus.dmem.peek(DMEM_BASE + 16, 4) == 99
        assert cache.lookup_line(DMEM_BASE + 16).valid
        assert not cache.lookup_line(DMEM_BASE + 16).dirty
        cache.reset()
        bus.dmem.reset()
        assert not cache.sets[0][0].valid and not cache.sets[0][0].dirty
        if cache_type is CoherentCache:
            assert bus.caches == [cache] and not bus.busy_lines
            assert cache.sets[0][0].coherence_state is CacheState.INVALID


def test_coherent_hit_store_waits_for_upgrade_before_committing():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(
        BusConfig(latency=2),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    cache = CoherentCache(CacheConfig(capacity_bytes=32, latency=3), bus, protocol=protocol)
    run(cache.request_read(DMEM_BASE, 4))
    line = cache.lookup_line(DMEM_BASE)
    assert isinstance(line, CoherentCacheLine) and line.coherence_state is CacheState.SHARED
    task = cache.request_write(DMEM_BASE, 42, 4)
    lookup = next(task)
    assert lookup.required_cycles == 3
    upgrade = next(task)
    assert "BusUpgr" in upgrade.message and upgrade.required_cycles == 2
    assert line.coherence_state is CacheState.SHARED and line.data == bytes(16)
    with pytest.raises(StopIteration):
        next(task)
    assert line.coherence_state is CacheState.MODIFIED and line.dirty
    assert cache.peek(DMEM_BASE, 4) == 42
    assert bus.dmem.peek(DMEM_BASE, 4) == 0 and not bus.busy_lines
