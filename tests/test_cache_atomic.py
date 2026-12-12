"""Memory-side AMOs preserve dirty data and exclude coherent line accesses."""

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
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.atomic import AtomicOperation as Op
from src.core.cache import CacheState
from src.memory.memory import DataMemory
from tests.helpers import run_task
from tests.test_cache import run

PROTOCOLS = [MSICoherentProtocol, MESICoherentProtocol, MOESICoherentProtocol]


def make_caches(protocol_type=None, latency=2):
    memory = DataMemory(
        DmemConfig(size=256, read_latency=latency, write_latency=latency, base_address=0)
    )
    config = CacheConfig(capacity_bytes=64, line_size_bytes=16, associativity=2, latency=1)
    if protocol_type is None:
        bus = Bus(BusConfig(latency=latency), memory)
        return memory, bus, [Cache(config, bus, hart_id=i) for i in range(3)]
    protocol = protocol_type()
    bus = SnoopBus(BusConfig(latency=latency), memory, protocol=protocol)
    caches = [CoherentCache(config, bus, protocol=protocol, hart_id=i) for i in range(3)]
    return memory, bus, caches


def run_concurrent(tasks):
    """Resume each ready request, including zero-cycle events, without host threads."""
    waiting, results, trace = {}, {}, []
    for cycle in range(500):
        for index, task in enumerate(tasks):
            if index in results:
                continue
            while index not in waiting or waiting[index].done(cycle):
                try:
                    event = next(task)
                except StopIteration as completed:
                    results[index] = completed.value
                    break
                event.start(cycle)
                waiting[index] = event
                trace.append((cycle, index, event.message))
        if len(results) == len(tasks):
            return results, trace
    pytest.fail("requests did not complete")


@pytest.mark.parametrize("protocol_type", [None, *PROTOCOLS])
@pytest.mark.parametrize("dirty", [False, True])
def test_atomic_preserves_line_bytes_and_invalidates_own_copy(protocol_type, dirty):
    memory, bus, (cache, _, _) = make_caches(protocol_type)
    memory.write(0, bytes(range(16)), 16, write_byte=True)
    run_task(cache.request_read(0, 4))
    if dirty:
        run_task(cache.request_write(0, 10, 4))
        run_task(cache.request_write(8, 99, 4))
    old = cache.peek(0, 4)
    neighbor = cache.peek(8, 4)
    assert run_task(cache.request_atomic(0, Op.ADD, 7)) == old
    assert memory.peek(0, 4) == old + 7
    assert memory.peek(8, 4) == neighbor
    assert cache.lookup_line(0).is_miss()
    assert run_task(cache.request_read(0, 4)) == old + 7


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
@pytest.mark.parametrize("shared", [False, True])
def test_peer_dirty_owner_is_written_back_before_atomic(protocol_type, shared):
    memory, bus, (owner, reader, requester) = make_caches(protocol_type)
    run_task(owner.request_write(0, 10, 4))
    if shared:
        assert run_task(reader.request_read(0, 4)) == 10
        if protocol_type is MOESICoherentProtocol:
            assert owner.lookup_line(0).coherence_state is CacheState.OWNED
            assert memory.peek(0, 4) == 0
    assert run_task(requester.request_atomic(0, Op.ADD, 3)) == 10
    assert memory.peek(0, 4) == 13
    assert all(cache.lookup_line(0).is_miss() for cache in bus.caches)
    assert not bus.busy_lines
    assert run_task(owner.request_read(0, 4)) == 13


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
@pytest.mark.parametrize("latency", [0, 2])
def test_concurrent_atomic_adds_do_not_lose_updates(protocol_type, latency):
    memory, bus, caches = make_caches(protocol_type, latency)
    run_task(caches[2].request_write(0, 10, 4))
    results, _ = run_concurrent([cache.request_atomic(0, Op.ADD, 1) for cache in caches])
    assert sorted(results.values()) == [10, 11, 12]
    assert memory.peek(0, 4) == 13
    assert not bus.busy_lines
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
def test_cached_read_waits_for_atomic_but_other_line_can_progress(protocol_type):
    memory, bus, (first, reader, other) = make_caches(protocol_type)
    run_task(first.request_write(0, 10, 4))
    run_task(reader.request_read(0, 4))
    atomic = first.request_atomic(0, Op.ADD, 1)
    next(atomic)  # cache lookup
    next(atomic)  # bus transfer, holding the target line
    assert bus.busy_lines == {0}
    read = reader.request_read(0, 4)
    next(read)
    assert "wait for cache line" in next(read).message
    assert run_task(other.request_atomic(16, Op.ADD, 5)) == 0
    assert memory.peek(16, 4) == 5
    assert run_task(atomic) == 10
    assert run_task(read) == 11
    assert not bus.busy_lines


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
@pytest.mark.parametrize("phase", ["Bus atomic", "DMEM write", "DMEM atomic"])
def test_cancel_does_not_apply_atomic_and_releases_locks(protocol_type, phase):
    memory, bus, (owner, _, requester) = make_caches(protocol_type)
    run_task(owner.request_write(0, 10, 4))
    task = requester.request_atomic(0, Op.ADD, 1)
    while not next(task).message.startswith(phase):
        pass
    task.close()
    assert not bus.busy_lines
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)
    assert run_task(owner.request_read(0, 4)) == 10
    assert run_task(requester.request_atomic(0, Op.ADD, 1)) == 10


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
def test_atomic_exception_releases_line_ownership(protocol_type):
    memory, bus, (owner, _, requester) = make_caches(protocol_type)
    run_task(owner.request_write(0, 10, 4))
    with pytest.raises(ValueError, match="unsupported atomic"):
        run_task(requester.request_atomic(0, "unsupported", 1))
    assert memory.peek(0, 4) == 10
    assert not bus.busy_lines
    assert all(not cell.state.locked and cell.state.active_accesses == 0 for cell in memory._data)


def test_plain_cache_does_not_claim_to_synchronize_peers():
    memory, _, (first, peer, _) = make_caches()
    run_task(peer.request_read(0, 4))
    assert run_task(first.request_atomic(0, Op.ADD, 1)) == 0
    assert memory.peek(0, 4) == 1
    assert run_task(peer.request_read(0, 4)) == 0


def test_snoop_bus_without_caches_forwards_to_memory():
    memory = DataMemory(DmemConfig(size=64, read_latency=2, write_latency=2, base_address=0))
    bus = SnoopBus(BusConfig(), memory, protocol=MSICoherentProtocol())
    assert run_task(bus.request_atomic(0, Op.ADD, 1)) == 0
    assert memory.peek(0, 4) == 1


def test_direct_bus_atomic_spans_multiple_coherent_lines():
    memory, bus, (owner, _, _) = make_caches(MOESICoherentProtocol)
    run_task(owner.request_write(12, 10, 4))
    run_task(owner.request_write(16, 20, 4))
    assert run_task(bus.request_atomic(12, Op.ADD, 1, size=8)) == (20 << 32) + 10
    assert memory.peek(12, 8) == (20 << 32) + 11
    assert owner.lookup_line(12).is_miss() and owner.lookup_line(16).is_miss()
    assert not bus.busy_lines


@pytest.mark.parametrize("protocol_type", [None, *PROTOCOLS])
@pytest.mark.parametrize("dirty", [False, True])
def test_forwarding_latency_counts_each_stage_once(protocol_type, dirty):
    memory, _, (cache, _, _) = make_caches(protocol_type, latency=2)
    if dirty:
        run_task(cache.request_write(0, 10, 4))
    old, events = run(cache.request_atomic(0, Op.ADD, 1))
    expected = ["Cache", "Bus", "DMEM"]
    if dirty:
        expected = (
            ["Cache", "Bus", "DMEM", "Bus", "DMEM"]
            if protocol_type is None
            else ["Cache", "Bus", "DMEM", "DMEM"]
        )
    assert [event.message.split()[0] for event in events] == expected
    # Every bus/write-back event costs 2; the final AMO costs read 2 + write 2.
    assert sum(event.required_cycles for event in events) == 1 + 2 * (len(expected) - 1) + 2
    assert old == (10 if dirty else 0)
    assert memory.peek(0, 4) == old + 1


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
def test_store_waits_until_atomic_releases_line(protocol_type):
    memory, bus, (first, writer, _) = make_caches(protocol_type)
    atomic = first.request_atomic(0, Op.ADD, 1)
    next(atomic)
    next(atomic)
    store = writer.request_write(0, 9, 4)
    next(store)
    assert "wait for cache line" in next(store).message
    assert run_task(atomic) == 0
    run_task(store)
    assert run_task(first.request_read(0, 4)) == 9
    assert not bus.busy_lines


@pytest.mark.parametrize("protocol_type", PROTOCOLS)
def test_cancel_waiting_atomic_does_not_release_another_request(protocol_type):
    _, bus, (first, second, _) = make_caches(protocol_type)
    atomic = first.request_atomic(0, Op.ADD, 1)
    next(atomic)
    next(atomic)
    waiter = second.request_atomic(0, Op.ADD, 1)
    next(waiter)
    assert "wait for cache line" in next(waiter).message
    waiter.close()
    assert bus.busy_lines == {0}
    assert run_task(atomic) == 0
    assert not bus.busy_lines
