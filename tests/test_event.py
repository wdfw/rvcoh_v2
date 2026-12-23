"""Tests for event timing and structured component metadata."""

from dataclasses import fields

import pytest

from src.core.event import Event, EventComponent, EventOperation


def test_event_fields_and_optional_metadata():
    event = Event(required_cycles=3, message="DMEM read")
    assert event.start_cycle is None
    assert event.completed_cycle is None
    assert event.message == "DMEM read"
    assert {field.name for field in fields(event)} == {
        "start_cycle",
        "required_cycles",
        "completed_cycle",
        "message",
        "component",
        "operation",
        "address",
        "size",
        "writer_hart_id",
    }
    assert event.component is None and event.operation is None and event.address is None
    assert event.size is None and event.writer_hart_id is None
    assert not hasattr(event, "hart_status")


def test_metadata_is_independent_of_message_and_timing():
    event = Event(
        2,
        "",
        component=EventComponent.CACHE,
        operation=EventOperation.READ,
        address=0x80000000,
    )
    event.start(3)
    assert event.done(5)
    assert event.component is EventComponent.CACHE
    assert event.operation is EventOperation.READ
    assert event.address == 0x80000000
    assert not hasattr(event, "miss_status")


def test_message_defaults_to_empty_string():
    assert Event(required_cycles=1).message == ""


def test_system_records_actual_start_and_completion():
    event = Event(3)
    event.start(5)
    assert event.start_cycle == 5
    assert event.completed_cycle is None
    assert event.done(9) is True
    assert event.start_cycle == 5
    assert event.completed_cycle == 9


def test_done_is_false_before_start():
    event = Event(3)
    assert event.done(100) is False
    assert event.completed_cycle is None


def test_done_checks_due_cycle_and_preserves_completion():
    event = Event(3)
    event.start(5)
    assert event.done(7) is False
    assert event.completed_cycle is None
    assert event.done(8) is True
    assert event.completed_cycle == 8
    assert event.done(10) is True
    assert event.completed_cycle == 8


def test_zero_cycle_event_completes_at_start():
    event = Event(0)
    event.start(5)
    assert event.done(5) is True
    assert event.completed_cycle == 5


@pytest.mark.parametrize("name", ["start_cycle", "completed_cycle"])
def test_timestamps_are_not_constructor_parameters(name):
    with pytest.raises(TypeError):
        Event(required_cycles=3, **{name: 5})
