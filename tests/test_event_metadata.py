"""Structured event metadata for component views and resource waits."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import MSICoherentProtocol
from src.config import BusConfig, CacheConfig
from src.config.memory import DmemConfig
from src.core.atomic import AtomicOperation
from src.core.event import EventComponent, EventOperation
from src.memory.memory import DMEM_BASE, DataMemory
from tests.helpers import run_task
from tests.test_cache import run
from tests.test_system import EXIT, make_system


@pytest.mark.parametrize("cached", [False, True])
@pytest.mark.parametrize(
    "operation",
    [
        EventOperation.READ,
        EventOperation.WRITE,
        EventOperation.ATOMIC,
        EventOperation.LOAD_RESERVED,
        EventOperation.STORE_CONDITIONAL,
    ],
)
def test_access_metadata_across_cache_bus_and_memory(cached, operation):
    memory = DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    bus = Bus(BusConfig(latency=2), memory)
    port = Cache(CacheConfig(), bus) if cached else bus
    address = DMEM_BASE + 4
    if operation is EventOperation.READ:
        task = port.request_read(address, 4)
    elif operation is EventOperation.WRITE:
        task = port.request_write(address, 42, 4)
    elif operation is EventOperation.ATOMIC:
        task = port.request_atomic(address, AtomicOperation.ADD, 1)
    elif operation is EventOperation.LOAD_RESERVED:
        task = port.request_load_reserved(address, 0)
    else:
        run_task(port.request_load_reserved(address, 0))
        task = port.request_store_conditional(address, 42, 0)
    _, events = run(task)
    first = events[0]
    assert first.operation is operation and first.address == address
    assert first.component is (EventComponent.CACHE if cached else EventComponent.BUS)
    for event in events:
        assert isinstance(event.component, EventComponent)
        assert isinstance(event.operation, EventOperation)
        assert event.address in (DMEM_BASE, address)
    assert events[-1].component is EventComponent.MEMORY


def test_memory_lock_wait_metadata():
    memory = DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3))
    owner = memory.request_atomic(DMEM_BASE, AtomicOperation.ADD, 1)
    next(owner)
    waiter = memory.request_read(DMEM_BASE, 4)
    event = next(waiter)
    assert event.component is EventComponent.MEMORY
    assert event.operation is EventOperation.WAIT and event.address == DMEM_BASE
    waiter.close()
    owner.close()


def test_bus_wait_reports_a_conflicting_line_not_an_unoccupied_target():
    bus = SnoopBus(BusConfig(), DataMemory(DmemConfig(size=64)), protocol=MSICoherentProtocol())
    bus.busy_lines.add(DMEM_BASE + 16)
    task = bus.acquire_lines({DMEM_BASE, DMEM_BASE + 16})
    event = next(task)
    assert event.component is EventComponent.BUS
    assert event.operation is EventOperation.WAIT
    assert event.address == DMEM_BASE + 16
    bus.release_lines({DMEM_BASE + 16})
    run_task(task)
    assert bus.busy_lines == {DMEM_BASE, DMEM_BASE + 16}


def test_coherence_transfers_keep_distinct_operation_types():
    protocol = MSICoherentProtocol()
    bus = SnoopBus(BusConfig(latency=2), DataMemory(DmemConfig(size=64)), protocol=protocol)
    cache = CoherentCache(CacheConfig(), bus, protocol=protocol)
    _, read_events = run(cache.request_read(DMEM_BASE, 4))
    _, upgrade_events = run(cache.request_write(DMEM_BASE, 42, 4))
    _, exclusive_events = run(cache.request_write(DMEM_BASE + 16, 42, 4))
    for events, operation in (
        (read_events, EventOperation.BUS_READ),
        (upgrade_events, EventOperation.BUS_UPGRADE),
        (exclusive_events, EventOperation.BUS_READ_EXCLUSIVE),
    ):
        transfers = [event for event in events if event.component is EventComponent.BUS]
        assert len(transfers) == 1 and transfers[0].operation is operation
        assert transfers[0].address == events[0].address


def test_cpu_events_preserve_instruction_address_in_completed_transactions():
    system = make_system(EXIT)
    system.run()
    events = [event for _, event in system.events]
    assert [event.address for event in events] == [0, 4, 8]
    assert all(event.component is EventComponent.CPU for event in events)
    assert all(event.operation is EventOperation.EXECUTE for event in events)
    assert system.transactions[0].events == [events[-1]]
