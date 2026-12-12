"""LR/SC forwarding and invalidation at coherent cache store completion."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.coherent_protocol import MSICoherentProtocol
from src.config import BusConfig
from src.config.memory import DmemConfig
from src.core.atomic import AtomicOperation
from src.memory.memory import DataMemory
from tests.helpers import run_task
from tests.test_cache_atomic import PROTOCOLS, make_caches, run_concurrent


@pytest.mark.parametrize("protocol", [None, *PROTOCOLS])
def test_lr_sc_through_cache_returns_latest_own_data(protocol):
    mm, bus, (cache, _, _) = make_caches(protocol)
    run_task(cache.request_write(0, 9, 4))
    run_task(cache.request_write(8, 77, 4))
    assert mm.peek(0, 4) == 0
    assert run_task(cache.request_load_reserved(0, 0)) == 9
    assert run_task(cache.request_store_conditional(0, 10, 0)) == 0
    assert mm.peek(0, 4) == 10 and mm.peek(8, 4) == 77
    assert cache.lookup_line(0).is_miss()
    assert not mm._reservations


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_lr_reads_dirty_peer_and_moesi_owned_data(protocol):
    mm, bus, (owner, reader, requester) = make_caches(protocol)
    run_task(owner.request_write(0, 9, 4))
    run_task(reader.request_read(0, 4))
    assert run_task(requester.request_load_reserved(0, 2)) == 9
    assert all(cache.lookup_line(0).is_miss() for cache in bus.caches)
    assert run_task(requester.request_store_conditional(0, 10, 2)) == 0
    assert run_task(reader.request_read(0, 4)) == 10


@pytest.mark.parametrize("protocol", [None, *PROTOCOLS])
def test_cached_store_invalidates_reservation_without_waiting_for_writeback(protocol):
    mm, bus, (first, writer, _) = make_caches(protocol)
    run_task(first.request_load_reserved(0, 0))
    run_task(writer.request_read(0, 4))
    assert all(c.state.reservations == {0} for c in mm._data[:4])
    run_task(writer.request_write(1, 7, 1))  # hit，只寫 Cache
    assert mm.peek(0, 4) == 0
    assert writer.lookup_line(0).dirty
    assert not mm._data[1].state.reservations
    assert run_task(first.request_store_conditional(0, 99, 0)) == 1
    assert run_task(writer.request_read(1, 1)) == 7


@pytest.mark.parametrize("protocol", PROTOCOLS)
@pytest.mark.parametrize("latency", [0, 2])
def test_two_harts_sc_compete_then_loser_retries(protocol, latency):
    mm, bus, (first, second, _) = make_caches(protocol, latency)
    assert run_task(first.request_load_reserved(0, 0)) == 0
    assert run_task(second.request_load_reserved(0, 1)) == 0
    results, _ = run_concurrent(
        [
            first.request_store_conditional(0, 1, 0),
            second.request_store_conditional(0, 1, 1),
        ]
    )
    assert sorted(results.values()) == [0, 1]
    loser = next(hart for hart, result in results.items() if result == 1)
    port = (first, second)[loser]
    assert run_task(port.request_load_reserved(0, loser)) == 1
    assert run_task(port.request_store_conditional(0, 2, loser)) == 0
    assert mm.peek(0, 4) == 2
    assert not bus.busy_lines and not mm._reservations


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_peer_amo_invalidates_lr_and_unrelated_line_write_does_not(protocol):
    mm, bus, (first, second, _) = make_caches(protocol)
    run_task(first.request_load_reserved(0, 0))
    run_task(second.request_write(16, 7, 4))
    assert run_task(first.request_store_conditional(0, 1, 0)) == 0
    run_task(first.request_load_reserved(0, 0))
    assert run_task(second.request_atomic(0, AtomicOperation.ADD, 1)) == 1
    assert run_task(first.request_store_conditional(0, 9, 0)) == 1
    assert mm.peek(0, 4) == 2


@pytest.mark.parametrize("protocol", PROTOCOLS)
@pytest.mark.parametrize("events", [1, 2, 3])
def test_sc_cancel_at_lookup_transfer_or_memory_clears_state(protocol, events):
    mm, bus, (cache, _, _) = make_caches(protocol)
    run_task(cache.request_load_reserved(0, 0))
    task = cache.request_store_conditional(0, 7, 0)
    for _ in range(events):
        next(task)
    task.close()
    assert not bus.busy_lines and not mm._reservations
    assert all(not c.state.locked and not c.state.reservations for c in mm._data)
    assert mm.peek(0, 4) == 0


@pytest.mark.parametrize("snoop", [False, True])
def test_bus_without_caches_forwards_lr_sc_and_preserves_latency(snoop):
    mm = DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0))
    bus = (
        SnoopBus(BusConfig(latency=2), mm, protocol=MSICoherentProtocol())
        if snoop
        else Bus(BusConfig(latency=2), mm)
    )
    for task, expected in [
        (bus.request_load_reserved(0, 7), 0),
        (bus.request_store_conditional(0, 8, 7), 0),
    ]:
        events = [next(task), next(task)]
        assert [event.required_cycles for event in events] == [2, 3]
        assert run_task(task) == expected
    assert mm.peek(0, 4) == 8


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_sc_waits_for_line_then_rechecks_reservation(protocol):
    mm, bus, (first, second, _) = make_caches(protocol)
    run_task(first.request_load_reserved(0, 0))
    owner = second.request_atomic(0, AtomicOperation.ADD, 1)
    next(owner)  # Cache lookup
    next(owner)  # Bus transfer，已取得 line
    sc = first.request_store_conditional(0, 99, 0)
    next(sc)
    assert "wait for cache line" in next(sc).message
    run_task(owner)
    assert run_task(sc) == 1
    assert mm.peek(0, 4) == 1
    assert not bus.busy_lines
