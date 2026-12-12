"""MESI/MOESI states, shared-bus timing, ownership and data preservation."""

from random import Random

import pytest

from src.cache.coherent_protocol import (
    CoherentProtocol,
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.core.cache import BusTransaction as Tx
from src.core.cache import CacheState as State
from src.memory.memory import DMEM_BASE
from tests.test_cache import run
from tests.test_msi import build, check_invariants, concurrent, states


def test_protocol_interface_is_abstract():
    with pytest.raises(TypeError):
        CoherentProtocol()


@pytest.mark.parametrize(
    "protocol,implementation",
    [
        ("MSI", MSICoherentProtocol),
        ("MESI", MESICoherentProtocol),
        ("MOESI", MOESICoherentProtocol),
    ],
)
def test_protocol_classes_use_common_interface(protocol, implementation):
    assert issubclass(implementation, CoherentProtocol)
    assert implementation.__name__ == f"{protocol}CoherentProtocol"


@pytest.mark.parametrize("protocol", [MESICoherentProtocol(), MOESICoherentProtocol()])
@pytest.mark.parametrize(
    "state,read,write",
    [
        (State.INVALID, Tx.READ, Tx.READ_EXCLUSIVE),
        (State.SHARED, None, Tx.UPGRADE),
        (State.EXCLUSIVE, None, None),
        (State.MODIFIED, None, None),
    ],
)
def test_cpu_transactions(protocol, state, read, write):
    assert protocol.cpu_transaction(state, "read") is read
    assert protocol.cpu_transaction(state, "write") is write


def test_owned_read_is_local_but_write_invalidates_sharers():
    assert MOESICoherentProtocol().cpu_transaction(State.OWNED, "read") is None
    assert MOESICoherentProtocol().cpu_transaction(State.OWNED, "write") is Tx.UPGRADE


@pytest.mark.parametrize("protocol", [MESICoherentProtocol(), MOESICoherentProtocol()])
@pytest.mark.parametrize(
    "state,transaction,expected",
    [
        (State.INVALID, Tx.READ, State.INVALID),
        (State.INVALID, Tx.READ_EXCLUSIVE, State.INVALID),
        (State.INVALID, Tx.UPGRADE, State.INVALID),
        (State.SHARED, Tx.READ, State.SHARED),
        (State.SHARED, Tx.READ_EXCLUSIVE, State.INVALID),
        (State.SHARED, Tx.UPGRADE, State.INVALID),
        (State.EXCLUSIVE, Tx.READ, State.SHARED),
        (State.EXCLUSIVE, Tx.READ_EXCLUSIVE, State.INVALID),
        (State.MODIFIED, Tx.READ_EXCLUSIVE, State.INVALID),
    ],
)
def test_common_snoop_transitions(protocol, state, transaction, expected):
    assert protocol.snoop(state, transaction) == (expected, False)


@pytest.mark.parametrize("state", [State.MODIFIED, State.OWNED])
def test_moesi_dirty_read_retains_owner_without_writeback(state):
    assert MOESICoherentProtocol().snoop(state, Tx.READ) == (State.OWNED, False)


@pytest.mark.parametrize("transaction", [Tx.READ_EXCLUSIVE, Tx.UPGRADE])
def test_moesi_owned_invalidates_for_another_writer(transaction):
    assert MOESICoherentProtocol().snoop(State.OWNED, transaction) == (State.INVALID, False)


def test_mesi_modified_read_requires_writeback():
    assert MESICoherentProtocol().snoop(State.MODIFIED, Tx.READ) == (State.SHARED, True)


@pytest.mark.parametrize("protocol", [MESICoherentProtocol(), MOESICoherentProtocol()])
@pytest.mark.parametrize("state", [State.MODIFIED, State.EXCLUSIVE])
def test_upgrade_cannot_have_an_exclusive_peer(protocol, state):
    with pytest.raises(RuntimeError):
        protocol.snoop(state, Tx.UPGRADE)


@pytest.mark.parametrize("protocol", [MESICoherentProtocol(), MOESICoherentProtocol()])
@pytest.mark.parametrize("shared", [False, True])
def test_fill_uses_peer_presence(protocol, shared):
    assert protocol.fill_state(Tx.READ, shared) is (State.SHARED if shared else State.EXCLUSIVE)
    assert protocol.fill_state(Tx.READ_EXCLUSIVE, shared) is State.MODIFIED
    assert protocol.fill_state(Tx.UPGRADE, shared) is State.MODIFIED


@pytest.mark.parametrize("protocol", ["MESI", "MOESI"])
def test_exclusive_fill_and_silent_write(protocol):
    caches, bus = build(protocol=protocol)
    _, events = run(caches[0].request_read(DMEM_BASE, 4))
    assert states(caches) == [State.EXCLUSIVE, State.INVALID]
    assert [e.required_cycles for e in events] == [0, 2, 3]
    _, events = run(caches[0].request_write(DMEM_BASE, 42, 4))
    assert states(caches) == [State.MODIFIED, State.INVALID]
    assert [e.message.split()[0] for e in events] == ["Cache"]
    assert bus.dmem.peek(DMEM_BASE, 4) == 0
    check_invariants(caches, bus)


@pytest.mark.parametrize("protocol", ["MESI", "MOESI"])
def test_clean_peer_prevents_exclusive_fill_and_upgrade_preserves_bytes(protocol):
    caches, bus = build(protocol=protocol)
    bus.dmem.write(DMEM_BASE, 42, 4)
    for cache in caches:
        assert run(cache.request_read(DMEM_BASE, 4))[0] == 42
    assert states(caches) == [State.SHARED, State.SHARED]
    _, events = run(caches[1].request_write(DMEM_BASE + 4, 99, 4))
    assert states(caches) == [State.INVALID, State.MODIFIED]
    assert [e.required_cycles for e in events] == [0, 2]
    assert "BusUpgr" in events[-1].message
    assert caches[1].peek(DMEM_BASE, 4) == 42
    assert bus.dmem.peek(DMEM_BASE + 4, 4) == 0
    check_invariants(caches, bus)


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("owner", [0, 2])
def test_dirty_owner_supplies_all_readers_even_when_memory_is_stale(protocol, owner):
    caches, bus = build(cores=3, protocol=protocol)
    run(caches[owner].request_write(DMEM_BASE, 42, 4))
    for i in range(3):
        if i == owner:
            continue
        value, events = run(caches[i].request_read(DMEM_BASE, 4))
        assert value == 42
        if protocol == "MOESI":
            assert not any(e.message.startswith("DMEM") for e in events)
            assert bus.dmem.peek(DMEM_BASE, 4) == 0
        check_invariants(caches, bus)
    expected = [State.SHARED] * 3
    if protocol == "MOESI":
        expected[owner] = State.OWNED
    assert states(caches) == expected


@pytest.mark.parametrize("writer", [0, 1, 2])
def test_owned_or_shared_writer_or_new_writer_takes_dirty_ownership(writer):
    caches, bus = build(cores=3, protocol="MOESI")
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    run(caches[1].request_read(DMEM_BASE, 4))
    assert states(caches) == [State.OWNED, State.SHARED, State.INVALID]
    _, events = run(caches[writer].request_write(DMEM_BASE + 4, 99, 4))
    expected = [State.INVALID] * 3
    expected[writer] = State.MODIFIED
    assert states(caches) == expected
    assert ("BusRdX" if writer == 2 else "BusUpgr") in events[-1].message
    assert not any(e.message.startswith("DMEM") for e in events)
    assert caches[writer].peek(DMEM_BASE, 4) == 42
    assert caches[writer].peek(DMEM_BASE + 4, 4) == 99
    check_invariants(caches, bus)


@pytest.mark.parametrize("action", ["flush", "evict"])
def test_owned_writeback_preserves_shared_copies(action):
    caches, bus = build(cores=3, size=16, protocol="MOESI")
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    run(caches[1].request_read(DMEM_BASE, 4))
    if action == "flush":
        _, events = run(caches[0].flush())
        expected = [State.SHARED, State.SHARED, State.INVALID]
    else:
        _, events = run(caches[0].request_read(DMEM_BASE + 16, 4))
        expected = [State.INVALID, State.SHARED, State.INVALID]
    assert bus.dmem.peek(DMEM_BASE, 4) == 42
    assert sum(e.message.startswith("DMEM write") for e in events) == 1
    assert states(caches) == expected
    assert run(caches[2].request_read(DMEM_BASE, 4))[0] == 42
    assert states(caches)[2] is State.SHARED
    check_invariants(caches, bus)


@pytest.mark.parametrize("stage", [1, 2])
def test_cancel_owned_flush_preserves_owner_and_releases_lock(stage):
    caches, bus = build(protocol="MOESI")
    run(caches[0].request_write(DMEM_BASE, 42, 4))
    run(caches[1].request_read(DMEM_BASE, 4))
    task = caches[0].flush()
    for _ in range(stage):
        next(task)
    task.close()
    assert not bus.busy_lines
    assert states(caches) == [State.OWNED, State.SHARED]
    assert bus.dmem.peek(DMEM_BASE, 4) == 0
    run(caches[0].flush())
    assert bus.dmem.peek(DMEM_BASE, 4) == 42
    check_invariants(caches, bus)


@pytest.mark.parametrize("protocol", ["MESI", "MOESI"])
def test_cancel_reader_during_bus_wait_keeps_exclusive_owner(protocol):
    caches, bus = build(protocol=protocol)
    run(caches[0].request_read(DMEM_BASE, 4))
    task = caches[1].request_read(DMEM_BASE, 4)
    next(task)
    next(task)
    task.close()
    assert not bus.busy_lines
    assert states(caches) == [State.EXCLUSIVE, State.INVALID]


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("timing", [(0, 0, 0), (2, 1, 3)])
@pytest.mark.parametrize("line_size", [16, 32])
def test_concurrent_read_sharing_writes_eviction_and_flush(protocol, timing, line_size):
    caches, bus = build(
        cores=4,
        size=line_size,
        line_size_bytes=line_size,
        protocol=protocol,
        lookup=timing[0],
        transfer=timing[1],
        memory=timing[2],
    )

    def worker(i):
        for turn in range(12):
            base = DMEM_BASE + (turn % 2) * 64
            yield from caches[i].request_write(base + i * 4, turn * 10 + i, 4)
            yield from caches[i].request_read(base + ((i + 1) % 4) * 4, 4)
            assert (yield from caches[i].request_read(base + i * 4, 4)) == turn * 10 + i

    concurrent([worker(i) for i in range(4)], caches, bus)
    concurrent([cache.flush() for cache in caches], caches, bus)
    for i in range(4):
        assert bus.dmem.peek(DMEM_BASE + i * 4, 4) == 100 + i
        assert bus.dmem.peek(DMEM_BASE + 64 + i * 4, 4) == 110 + i


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("line_size", [4, 16, 32, 64])
def test_random_reads_writes_and_flush_match_byte_reference(protocol, line_size):
    caches, bus = build(cores=4, size=line_size * 2, line_size_bytes=line_size, protocol=protocol)
    reference = bytearray(256)
    rng = Random(42)
    for _ in range(160):
        cache = caches[rng.randrange(4)]
        size = rng.choice([1, 2, 4])
        offset = rng.randrange(256 // size) * size
        address = DMEM_BASE + offset
        if rng.randrange(2):
            value = rng.randrange(1 << (size * 8))
            run(cache.request_write(address, value, size))
            reference[offset : offset + size] = value.to_bytes(size, "little")
        else:
            assert (
                run(cache.request_read(address, size, read_byte=True))[0]
                == reference[offset : offset + size]
            )
        check_invariants(caches, bus)
    for cache in caches:
        run(cache.flush())
    assert bus.dmem.peek(DMEM_BASE, 256, read_byte=True) == reference
