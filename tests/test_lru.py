"""LRU ordering, independent sets, and ordinary/coherent cache integration."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.cache.replacement_policy import LRUReplacementPolicy
from src.config import BusConfig, Config
from src.config.memory import DmemConfig
from src.memory.memory import DMEM_BASE, DataMemory
from tests.test_cache import run


@pytest.mark.parametrize("ways", [1, 2, 4, 8])
def test_lru_order_is_per_set_and_resettable(ways):
    policy = LRUReplacementPolicy()
    for _ in range(2):
        for way in range(ways):
            policy.touch(0, way)
            policy.touch(1, ways - 1 - way)
        assert policy.choose_victim(ways, set_index=0) == 0
        assert policy.choose_victim(ways, set_index=1) == ways - 1
        for way in range(ways):
            assert policy.choose_victim(ways) == way
            policy.touch(0, way)
        policy.reset()
        assert policy.choose_victim(ways) == 0


@pytest.fixture(params=[None, MSICoherentProtocol, MESICoherentProtocol, MOESICoherentProtocol])
def caches(request):
    config = Config.from_mapping(
        {
            "cache": {
                "capacity_bytes": "2^6",
                "line_size_bytes": "2^4",
                "associativity": 2,
                "replacement": "LRU",
            }
        }
    ).cache
    memory = DataMemory(DmemConfig(size=4096, read_latency=3, write_latency=3))
    if request.param is None:
        bus = Bus(BusConfig(), memory)
        return [Cache(config, bus, hart_id=i) for i in range(2)]
    protocol = request.param()
    bus = SnoopBus(BusConfig(), memory, protocol=protocol)
    return [CoherentCache(config, bus, protocol=protocol, hart_id=i) for i in range(2)]


@pytest.mark.parametrize("operation", ["read", "write"])
def test_lru_hit_updates_but_debug_and_other_sets_do_not(caches, operation):
    cache = caches[0]
    a, b, c = (DMEM_BASE + offset for offset in (0, 32, 64))
    for _ in range(2):
        run(cache.request_read(a, 4))
        run(cache.request_read(b, 4))
        if operation == "read":
            run(cache.request_read(a, 4))
        else:
            run(cache.request_write(a, 99, 4))
        cache.peek(b, 4)
        run(cache.request_read(DMEM_BASE + 16, 4))
        run(cache.request_read(c, 4))
        assert cache.lookup_line(a).is_hit()
        assert cache.lookup_line(b).is_miss()
        assert cache.lookup_line(c).is_hit()
        cache.reset()


def test_lru_dirty_victim_writes_back(caches):
    cache = caches[0]
    for offset, value in [(0, 11), (32, 22), (64, 33)]:
        run(cache.request_write(DMEM_BASE + offset, value, 4))
    assert cache.lookup_line(DMEM_BASE).is_miss()
    assert cache.bus.dmem.peek(DMEM_BASE, 4) == 11


def test_lru_invalid_way_is_preferred(caches):
    cache = caches[0]
    for offset in (0, 32):
        run(cache.request_read(DMEM_BASE + offset, 4))
    if isinstance(cache, CoherentCache):
        run(caches[1].request_write(DMEM_BASE + 32, 42, 4))
    else:
        cache.lookup_line(DMEM_BASE + 32).valid = False
    run(cache.request_read(DMEM_BASE + 64, 4))
    assert cache.lookup_line(DMEM_BASE).is_hit()
    assert cache.lookup_line(DMEM_BASE + 64).is_hit()


def test_snoop_does_not_refresh_lru(caches):
    cache, peer = caches
    for offset in (0, 32):
        run(cache.request_write(DMEM_BASE + offset, offset + 1, 4))
    run(peer.request_read(DMEM_BASE, 4))
    run(cache.request_read(DMEM_BASE + 64, 4))
    assert cache.lookup_line(DMEM_BASE).is_miss()
    assert cache.lookup_line(DMEM_BASE + 32).is_hit()


def test_cancelled_access_does_not_refresh_lru(caches):
    cache = caches[0]
    for offset in (0, 32):
        run(cache.request_read(DMEM_BASE + offset, 4))
    task = cache.request_read(DMEM_BASE, 4)
    next(task)
    task.close()
    run(cache.request_read(DMEM_BASE + 64, 4))
    assert cache.lookup_line(DMEM_BASE).is_miss()
