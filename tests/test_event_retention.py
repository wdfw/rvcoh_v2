"""Limit raw history and keep one completed transaction slot per Hart."""

from dataclasses import asdict, replace
from weakref import ref

import pytest

from src.config import SystemConfig
from src.core.event import Event, EventComponent, EventOperation, Transication
from src.system import System
from src.ui.app import App
from src.ui.bus_panel import _wait_start, active_requests, request_lines
from src.ui.config_form import config_to_mapping
from tests.test_system import DMEM_BASE, EXIT, LOAD, NOP, STORE, make_system
from tests.test_ui_bus import coherent_system


def configured(base, limit):
    config = replace(base.config, system=replace(base.config.system, keeping_event=limit))
    return System(config, base.loader)


@pytest.mark.parametrize("value", [None, 0, 1, 100])
def test_keeping_event_accepts_none_and_nonnegative_integers(value):
    SystemConfig(keeping_event=value).validate()
    assert SystemConfig().keeping_event is None


@pytest.mark.parametrize("value", [-1, True, False, 1.5, "0"])
def test_keeping_event_rejects_invalid_values(value):
    with pytest.raises((TypeError, ValueError), match="keeping_event"):
        SystemConfig(keeping_event=value).validate()


@pytest.mark.parametrize("limit", [None, 0, 1, 4, 100])
def test_raw_history_is_latest_n_and_machine_results_are_identical(limit):
    full = make_system([STORE, LOAD, *EXIT], cores=2)
    limited = configured(full, limit)
    for system in (full, limited):
        for hart in system.harts:
            hart.write_reg(1, DMEM_BASE)
            hart.write_reg(2, 42)
    while not full.finished:
        full.step()
        limited.step()
        expected = full.events if limit is None else full.events[-limit:] if limit else []
        assert limited.events == expected
        assert limited.cycle == full.cycle
        assert [h.regs for h in limited.harts] == [h.regs for h in full.harts]
    assert limited.dmem.peek(DMEM_BASE, 4) == full.dmem.peek(DMEM_BASE, 4)
    limited.reset()
    assert limited.events == limited.active_transactions == []
    assert limited.transactions == [None, None]


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_completed_slots_are_overwritten_and_old_tasks_are_released(cores):
    system = configured(make_system([NOP] * 100 + EXIT, cores=cores), 0)
    slots = system.transactions
    assert slots == [None] * cores
    system.step()
    old_tasks = [ref(task) for task in slots]
    old_events = [ref(task.events[0]) for task in slots]
    system.step()
    assert all(task() is None for task in old_tasks)
    assert all(event() is None for event in old_events)
    while not system.finished:
        system.step()
        assert system.transactions is slots and len(slots) == cores
        assert all(task.hart_id == hart and task.done() for hart, task in enumerate(slots))
        assert not system.events
    system.reset()
    assert system.transactions is slots and slots == [None] * cores


def test_completion_updates_only_its_hart_slot_even_out_of_order():
    system = make_system(EXIT, cores=3)
    first = Transication(2, (event for event in ()))
    second = Transication(0, (event for event in ()))
    replacement = Transication(2, (event for event in ()))
    system._resume(first)
    assert system.transactions == [None, None, first]
    system._resume(second)
    system._resume(replacement)
    assert system.transactions == [second, None, replacement]


def test_wait_events_are_no_longer_merged():
    system = configured(make_system(EXIT), 0)

    def waiting():
        for _ in range(100):
            yield Event(1, component=EventComponent.BUS, operation=EventOperation.WAIT, address=32)

    task = Transication(0, waiting())
    system._resume(task)
    assert system.transactions == [None]
    for cycle in range(1, 101):
        active = task.events[-1]
        system.cycle = cycle
        system._update_transactions()
        assert active.completed_cycle == cycle
        assert len(task.events) == min(cycle + 1, 100) and not system.events
        if not task.done():
            assert system.transactions == [None]
            assert task.events[-1].completed_cycle is None
            assert _wait_start(task) == 0
    assert system.transactions == [task]
    assert all(event.required_cycles == 1 for event in task.events)
    assert [event.start_cycle for event in task.events] == list(range(100))
    assert not hasattr(system, "merge") and not hasattr(system, "_mergeable_waits")


def test_ui_forces_zero_without_exposing_an_external_field():
    system = configured(make_system([NOP] * 4 + EXIT), 50)
    system.step()
    assert system.events
    app = App(system)
    assert app.system is system and system.config.system.keeping_event == 0
    assert system.events == [] and app.started
    assert "keeping_event" not in config_to_mapping(system.config)["system"]
    app.step()
    assert system.events == []
    app.reset()
    app.change_mode("MSI")
    assert app.system.config.system.keeping_event == 0
    app.step()
    assert app.system.events == []


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_retention_preserves_concurrent_bus_display_and_cache_results(protocol):
    full = coherent_system([STORE, LOAD, *EXIT], protocol=protocol)
    limited = configured(full, 0)
    for hart in limited.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    while not full.finished:
        full.step()
        limited.step()
        assert limited.cycle == full.cycle
        assert [h.regs for h in limited.harts] == [h.regs for h in full.harts]
        assert [request_lines(limited, task) for task in active_requests(limited)] == [
            request_lines(full, task) for task in active_requests(full)
        ]
        assert [
            [asdict(line) for ways in cache.sets for line in ways] for cache in limited.caches
        ] == [[asdict(line) for ways in cache.sets for line in ways] for cache in full.caches]
