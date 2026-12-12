"""Per-byte reservations, conditional commits and cleanup."""

import pytest

from src.config.memory import DmemConfig
from src.core.atomic import AtomicOperation
from src.memory.memory import DataMemory
from tests.helpers import run_task


def memory():
    return DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3, base_address=0x1000))


def assert_idle(mm):
    assert all(not c.state.locked and c.state.active_accesses == 0 for c in mm._data)


def test_lr_reserves_on_completion_then_sc_stores_and_clears():
    mm = memory()
    mm.write(0x1004, 0xFFFFFFFF, 4)
    lr = mm.request_load_reserved(0x1004, 7)
    assert next(lr).message.startswith("DMEM lr")
    assert not any(c.state.reservations for c in mm._data)
    assert run_task(lr) == 0xFFFFFFFF
    assert all(c.state.reservations == {7} for c in mm._data[4:8])
    assert_idle(mm)
    sc = mm.request_store_conditional(0x1004, 42, 7)
    assert next(sc).message.startswith("DMEM sc")
    assert mm.peek(0x1004, 4) == 0xFFFFFFFF
    assert all(c.state.locked for c in mm._data[4:8])
    assert run_task(sc) == 0
    assert mm.peek(0x1004, 4) == 42
    assert not mm._reservations
    assert not any(c.state.reservations for c in mm._data)
    assert_idle(mm)
    assert run_task(mm.request_store_conditional(0x1004, 99, 7)) == 1
    assert mm.peek(0x1004, 4) == 42


@pytest.mark.parametrize(
    "address,size,overlap",
    [
        (0x1000, 4, False),
        (0x1003, 2, True),
        (0x1004, 4, True),
        (0x1007, 1, True),
        (0x1008, 4, False),
    ],
)
@pytest.mark.parametrize("write_kind", ["direct", "timed", "atomic"])
def test_overlapping_writes_invalidate_even_if_value_is_unchanged(
    address, size, overlap, write_kind
):
    mm = memory()
    run_task(mm.request_load_reserved(0x1004, 0))
    if write_kind == "direct":
        mm.write(address, 0, size)
    elif write_kind == "timed":
        run_task(mm.request_write(address, 0, size))
    else:
        run_task(mm.request_atomic(address, AtomicOperation.SWAP, 0, size))
    assert run_task(mm.request_store_conditional(0x1004, 42, 0)) == int(overlap)
    assert mm.peek(0x1004, 4) == (0 if overlap else 42)


def test_new_lr_replaces_only_its_harts_previous_reservation():
    mm = memory()
    run_task(mm.request_load_reserved(0x1004, 0))
    run_task(mm.request_load_reserved(0x1004, 1))
    run_task(mm.request_load_reserved(0x1008, 0))
    assert all(c.state.reservations == {1} for c in mm._data[4:8])
    assert all(c.state.reservations == {0} for c in mm._data[8:12])
    assert run_task(mm.request_store_conditional(0x1004, 42, 0)) == 1
    assert all(not c.state.reservations for c in mm._data[8:12])
    assert run_task(mm.request_store_conditional(0x1004, 42, 1)) == 0


def test_concurrent_sc_has_exactly_one_winner():
    mm = memory()
    for hart in (0, 1):
        run_task(mm.request_load_reserved(0x1004, hart))
    first = mm.request_store_conditional(0x1004, 10, 0)
    second = mm.request_store_conditional(0x1004, 20, 1)
    next(first)
    assert "wait for range" in next(second).message
    assert run_task(first) == 0
    assert run_task(second) == 1
    assert mm.peek(0x1004, 4) == 10
    assert_idle(mm)


def test_inflight_write_before_lr_completion_is_observed_and_after_lr_invalidates():
    mm = memory()
    write = mm.request_write(0x1004, 7, 4)
    next(write)
    lr = mm.request_load_reserved(0x1004, 0)
    next(lr)
    run_task(write)
    assert run_task(lr) == 7
    assert run_task(mm.request_store_conditional(0x1004, 8, 0)) == 0
    write = mm.request_write(0x1004, 9, 4)
    next(write)
    assert run_task(mm.request_load_reserved(0x1004, 0)) == 8
    sc = mm.request_store_conditional(0x1004, 10, 0)
    assert "wait for range" in next(sc).message
    run_task(write)
    assert run_task(sc) == 1
    assert mm.peek(0x1004, 4) == 9


@pytest.mark.parametrize("operation", ["lr", "sc", "sc_wait"])
def test_cancel_releases_locks_and_does_not_commit(operation):
    mm = memory()
    run_task(mm.request_load_reserved(0x1004, 0))
    owner = mm.request_atomic(0x1004, AtomicOperation.ADD, 1)
    if operation == "sc_wait":
        next(owner)
    task = (
        mm.request_load_reserved(0x1008, 0)
        if operation == "lr"
        else mm.request_store_conditional(0x1004, 7, 0)
    )
    next(task)
    task.close()
    owner.close()
    assert not mm._reservations
    assert not any(c.state.reservations for c in mm._data)
    assert mm.peek(0x1004, 4) == 0
    assert_idle(mm)


def test_reset_and_invalid_sc_clear_reservations():
    mm = memory()
    run_task(mm.request_load_reserved(0x1004, 0))
    with pytest.raises(IndexError):
        run_task(mm.request_store_conditional(0x1020, 42, 0))
    assert not mm._reservations
    run_task(mm.request_load_reserved(0x1004, 0))
    mm.reset()
    assert not mm._reservations
    assert run_task(mm.request_store_conditional(0x1004, 42, 0)) == 1


def test_sc_checks_reservation_again_at_commit():
    mm = memory()
    run_task(mm.request_load_reserved(0x1004, 0))
    sc = mm.request_store_conditional(0x1004, 7, 0)
    next(sc)
    mm.invalidate_reservations(0x1006, 1)
    assert run_task(sc) == 1
    assert mm.peek(0x1004, 4) == 0
