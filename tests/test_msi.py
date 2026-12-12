"""MSI transitions, snoop timing and concurrent line ownership."""

import pytest

from src.bus.snoop_bus import SnoopBus
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.cache import BusTransaction as Tx
from src.core.cache import CacheState as State
from src.memory.memory import DMEM_BASE, DataMemory
from tests.test_cache import run


def build(
    cores=2,
    *,
    size=32,
    line_size_bytes=16,
    lookup=0,
    transfer=2,
    memory=3,
    protocol="MSI",
):
    if protocol == "MSI":
        protocol = MSICoherentProtocol()
    elif protocol == "MESI":
        protocol = MESICoherentProtocol()
    else:
        protocol = MOESICoherentProtocol()
    bus = SnoopBus(
        BusConfig(latency=transfer),
        DataMemory(DmemConfig(size=256, read_latency=memory, write_latency=memory)),
        protocol=protocol,
    )
    caches = [
        CoherentCache(
            CacheConfig(
                capacity_bytes=size,
                line_size_bytes=line_size_bytes,
                associativity=1,
                latency=lookup,
            ),
            bus,
            protocol=protocol,
            hart_id=i,
        )
        for i in range(cores)
    ]
    return caches, bus


def states(caches, address=DMEM_BASE):
    return [
        line.coherence_state if (line := c.lookup_line(address)).is_hit() else State.INVALID
        for c in caches
    ]


def check_invariants(caches, bus):
    addresses = {
        (line.tag * c.config.num_sets + index) * c.config.line_size_bytes
        for c in caches
        for index, ways in enumerate(c.sets)
        for line in ways
        if line.valid
    }
    for address in addresses:
        lines = [line for c in caches if (line := c.lookup_line(address)).is_hit()]
        if any(line.coherence_state in (State.MODIFIED, State.EXCLUSIVE) for line in lines):
            assert len(lines) == 1
        owners = [line for line in lines if line.coherence_state is State.OWNED]
        assert len(owners) <= 1
        if owners:
            assert all(line.coherence_state in (State.OWNED, State.SHARED) for line in lines)
            assert all(line.data == owners[0].data for line in lines)
        elif not any(line.dirty for line in lines):
            for line in lines:
                assert line.data == bus.dmem.peek(address, len(line.data), read_byte=True)


def concurrent(tasks, caches, bus):
    """Drive outstanding requests in event-list order, checking every transition."""
    pending, history, results = [], [], {}
    cycle = 0

    def resume(owner):
        try:
            event = next(tasks[owner])
        except StopIteration as result:
            results[owner] = result.value
        else:
            event.start(cycle)
            pending.append((owner, event))
        check_invariants(caches, bus)

    for owner in range(len(tasks)):
        resume(owner)
    while pending:
        index = 0
        while index < len(pending):
            owner, event = pending[index]
            if event.done(cycle):
                del pending[index]
                history.append((owner, event))
                resume(owner)
            else:
                index += 1
        if pending:
            cycle += 1
            assert cycle < 10000
    assert not bus.busy_lines
    return results, history, cycle


@pytest.mark.parametrize(
    "state,op,tx",
    [
        (State.INVALID, "read", Tx.READ),
        (State.INVALID, "write", Tx.READ_EXCLUSIVE),
        (State.SHARED, "read", None),
        (State.SHARED, "write", Tx.UPGRADE),
        (State.MODIFIED, "read", None),
        (State.MODIFIED, "write", None),
    ],
)
def test_cpu_transitions(state, op, tx):
    assert MSICoherentProtocol().cpu_transaction(state, op) is tx


@pytest.mark.parametrize(
    "state,tx,result,write_back",
    [
        (State.INVALID, Tx.READ, State.INVALID, False),
        (State.INVALID, Tx.READ_EXCLUSIVE, State.INVALID, False),
        (State.INVALID, Tx.UPGRADE, State.INVALID, False),
        (State.SHARED, Tx.READ, State.SHARED, False),
        (State.SHARED, Tx.READ_EXCLUSIVE, State.INVALID, False),
        (State.SHARED, Tx.UPGRADE, State.INVALID, False),
        (State.MODIFIED, Tx.READ, State.SHARED, True),
        (State.MODIFIED, Tx.READ_EXCLUSIVE, State.INVALID, False),
    ],
)
def test_snoop_transitions(state, tx, result, write_back):
    assert MSICoherentProtocol().snoop(state, tx) == (result, write_back)


def test_modified_peer_rejects_upgrade():
    with pytest.raises(RuntimeError):
        MSICoherentProtocol().snoop(State.MODIFIED, Tx.UPGRADE)


def test_shared_upgrade_invalidates_peers_without_memory_access():
    caches, bus = build(cores=3)
    for c in caches:
        run(c.request_read(DMEM_BASE, 4))
    assert states(caches) == [State.SHARED] * 3
    _, events = run(caches[1].request_write(DMEM_BASE, 42, 4))
    assert states(caches) == [State.INVALID, State.MODIFIED, State.INVALID]
    assert [e.required_cycles for e in events] == [0, 2]
    assert "BusUpgr" in events[-1].message
    assert bus.dmem.peek(DMEM_BASE, 4) == 0
    check_invariants(caches, bus)


def test_modified_read_waits_for_writeback_then_both_become_shared():
    caches, bus = build()
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    task = caches[1].request_read(DMEM_BASE, 4)
    for _ in range(3):
        event = next(task)
        assert states(caches) == [State.MODIFIED, State.INVALID]
        assert bus.dmem.peek(DMEM_BASE, 4) == 0
    assert event.message.startswith("DMEM write")
    with pytest.raises(StopIteration) as result:
        next(task)
    assert result.value.value == 42
    assert states(caches) == [State.SHARED, State.SHARED]
    assert bus.dmem.peek(DMEM_BASE, 4) == 42


def test_modified_ownership_transfer_preserves_bytes_without_dmem_write():
    caches, bus = build()
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    _, events = run(caches[1].request_write(DMEM_BASE + 4, 99, 4))
    assert states(caches) == [State.INVALID, State.MODIFIED]
    assert not any(e.message.startswith("DMEM") for e in events)
    assert caches[1].peek(DMEM_BASE, 4) == 42
    assert caches[1].peek(DMEM_BASE + 4, 4) == 99
    assert bus.dmem.peek(DMEM_BASE, 8) == 0
    run(caches[1].flush())
    assert bus.dmem.peek(DMEM_BASE, 4) == 42
    assert bus.dmem.peek(DMEM_BASE + 4, 4) == 99
    check_invariants(caches, bus)


@pytest.mark.parametrize("lookup,transfer,memory", [(0, 0, 0), (0, 2, 3), (3, 1, 2)])
@pytest.mark.parametrize("size,line_size_bytes", [(16, 16), (64, 16), (64, 32)])
@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_concurrent_false_sharing_and_evictions_preserve_each_word(
    lookup, transfer, memory, size, line_size_bytes, protocol
):
    caches, bus = build(
        4,
        size=size,
        line_size_bytes=line_size_bytes,
        lookup=lookup,
        transfer=transfer,
        memory=memory,
        protocol=protocol,
    )

    def worker(i):
        for turn in range(8):
            address = DMEM_BASE + (turn % 2) * 64 + i * 4
            yield from caches[i].request_write(address, turn * 10 + i, 4)
            assert (yield from caches[i].request_read(address, 4)) == turn * 10 + i

    concurrent([worker(i) for i in range(4)], caches, bus)
    for cache in caches:
        run(cache.flush())
    for i in range(4):
        assert bus.dmem.peek(DMEM_BASE + i * 4, 4) == 60 + i
        assert bus.dmem.peek(DMEM_BASE + 64 + i * 4, 4) == 70 + i


def test_different_lines_keep_overlapping_memory_requests():
    caches, bus = build()
    _, events, cycle = concurrent(
        [
            caches[0].request_write(DMEM_BASE, 1, 4),
            caches[1].request_write(DMEM_BASE + 16, 2, 4),
        ],
        caches,
        bus,
    )
    assert cycle == 5
    assert not any("wait for" in e.message for _, e in events)


def test_lookup_rechecks_shared_line_invalidated_during_latency():
    caches, bus = build(lookup=3)
    for c in caches:
        run(c.request_read(DMEM_BASE, 4))
    task = caches[0].request_write(DMEM_BASE + 4, 8, 4)
    next(task)  # Cache lookup 正在等待，其他 Hart 取得寫入權。
    run(caches[1].request_write(DMEM_BASE, 7, 4))
    _, events = run(task)
    assert "BusRdX" in events[0].message
    assert states(caches) == [State.MODIFIED, State.INVALID]
    assert caches[0].peek(DMEM_BASE, 4) == 7
    assert caches[0].peek(DMEM_BASE + 4, 4) == 8


@pytest.mark.parametrize("stage", [1, 2])
def test_cancel_snoop_releases_reservation_and_preserves_owner(stage):
    caches, bus = build()
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    task = caches[1].request_read(DMEM_BASE, 4)
    for _ in range(stage + 1):
        next(task)
    assert bus.busy_lines
    task.close()
    assert not bus.busy_lines and states(caches) == [State.MODIFIED, State.INVALID]
    assert run(caches[1].request_read(DMEM_BASE, 4))[0] == 42


def test_cancelling_waiter_does_not_release_owners_reservation():
    caches, bus = build()
    owner = caches[0].request_write(DMEM_BASE, 42, 4)
    next(owner)
    next(owner)
    waiter = caches[1].request_read(DMEM_BASE, 4)
    next(waiter)
    assert "wait for" in next(waiter).message
    waiter.close()
    assert bus.busy_lines == {DMEM_BASE}
    owner.close()
    assert not bus.busy_lines


def test_line_size_mismatch_is_rejected_on_connection():
    caches, bus = build()
    with pytest.raises(ValueError, match="line_size_bytes"):
        CoherentCache(CacheConfig(line_size_bytes=32), bus, protocol=MSICoherentProtocol())
