"""Cache-owned access status and independent Hart pipeline stages."""

from dataclasses import replace

import pytest

from src.core.cache import CacheState, CacheStatus
from src.core.hart_stage import HartStage
from src.memory.memory import DMEM_BASE
from src.system import System
from tests.helpers import run_task
from tests.test_hart_atomic import amo
from tests.test_system import EXIT, LOAD, STORE, make_system
from tests.test_system_cache import build


def cached_system(words, protocol, cores=1):
    base = build(words, cores=cores)
    config = replace(base.config, system=replace(base.config.system, protocol=protocol))
    system = System(config, base.loader)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
    return system


def seed_line(cache, state):
    tag, index, _ = cache.decode_address(DMEM_BASE)
    line = cache.sets[index][0]
    line.tag, line.coherence_state = tag, state


def test_enum_contains_only_cache_access_states():
    assert {status.name for status in CacheStatus} == {"IDLE", "HIT", "MISS", "UPGRADE"}


@pytest.mark.parametrize("word", [LOAD, STORE, amo()])
@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
def test_hart_retains_stage_without_cache_status(word, mode):
    system = make_system([word, *EXIT]) if mode == "DIRECT" else cached_system([word, *EXIT], mode)
    hart = system.harts[0]
    hart.write_reg(1, DMEM_BASE)
    assert not hasattr(hart, "status")
    for event in hart.step():
        assert not hasattr(event, "hart_status") and not hasattr(event, "cache_status")
    system.run()
    assert hart.stage is HartStage.EXITED
    assert all(cache.status is CacheStatus.IDLE for cache in system.caches)
    system.reset()
    assert hart.stage is HartStage.IDLE


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_cache_miss_hit_completion_and_cancel(protocol):
    system = cached_system(EXIT, protocol)
    cache = system.caches[0]
    assert cache.status is CacheStatus.IDLE and not hasattr(cache, "hart")
    for _event in cache.request_read(DMEM_BASE, 4):
        assert cache.status is CacheStatus.MISS
    assert cache.status is CacheStatus.IDLE
    request = cache.request_read(DMEM_BASE, 4)
    next(request)
    assert cache.status is CacheStatus.HIT
    request.close()
    assert cache.status is CacheStatus.IDLE
    run_task(cache.request_read(DMEM_BASE, 4))
    assert cache.status is CacheStatus.IDLE


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_upgrade_then_idle(protocol):
    system = cached_system(EXIT, protocol)
    cache = system.caches[0]
    seed_line(cache, CacheState.SHARED)
    for _event in cache.request_write(DMEM_BASE, 42, 4):
        assert cache.status is CacheStatus.UPGRADE
    assert cache.status is CacheStatus.IDLE
    assert cache.lookup_line(DMEM_BASE).coherence_state is CacheState.MODIFIED


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_invalidation_during_upgrade_retries_as_miss(protocol):
    system = cached_system([STORE, *EXIT], protocol, cores=2)
    for cache in system.caches:
        seed_line(cache, CacheState.SHARED)
    system.step()
    assert all(cache.status is CacheStatus.UPGRADE for cache in system.caches)
    for _ in range(20):
        system.step()
        if system.caches[1].status is CacheStatus.MISS:
            break
    assert system.caches[1].status is CacheStatus.MISS
    system.run()
    assert all(cache.status is CacheStatus.IDLE for cache in system.caches)


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_reset_closes_dirty_eviction_and_releases_locks(protocol):
    system = cached_system([LOAD, *EXIT], protocol)
    cache = system.caches[0]
    seed_line(cache, CacheState.MODIFIED)
    system.harts[0].write_reg(1, DMEM_BASE + cache.config.capacity_bytes)
    system.step()
    assert system.bus.busy_lines and cache.status is CacheStatus.MISS
    system.reset()
    assert not system.bus.busy_lines and not system.active_transactions
    assert cache.status is CacheStatus.IDLE


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_atomic_bypass_does_not_report_cache_miss(protocol):
    system = cached_system([amo(), *EXIT], protocol)
    cache = system.caches[0]
    for _event in system.harts[0].step():
        assert cache.status is CacheStatus.IDLE
