"""Format Hart stages and cache access colors without inferring component state."""

from src.core.event import EventComponent
from src.ui.theme import (
    HART_EXITED,
    HART_IDLE,
    HART_MISS,
    HART_RUNNING,
    HART_STAGE_COLORS,
    HART_UPGRADE,
)


def cache_request(task):
    if task is None:
        return None
    return next((e for e in reversed(task.events) if e.component is EventComponent.CACHE), None)


def event_status(event, separator=" / ") -> str:
    """Display the component and operation without parsing messages."""
    parts = (event.component, event.operation)
    return separator.join(part.value.upper() for part in parts if part is not None)


def hart_status(hart) -> str:
    return hart.stage.value.upper()


def status_color(status: str):
    if status == "IDLE":
        return HART_IDLE
    if status == "MISS":
        return HART_MISS
    if status == "UPGRADE":
        return HART_UPGRADE
    if status == "EXITED":
        return HART_EXITED
    return HART_STAGE_COLORS.get(status, HART_RUNNING)
