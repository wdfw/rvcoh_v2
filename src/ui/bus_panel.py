"""Observe concurrent requests and coherence waits without changing cache state."""

from src.bus.snoop_bus import SnoopBus
from src.config import DISPLAY_CONFIG
from src.core.cache import CacheState
from src.core.event import EventComponent, EventOperation
from src.ui.hart_status import event_status
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import (
    DIM_TEXT,
    HIGHLIGHT,
    LINE_HEIGHT,
    PADDING,
    TEXT,
    draw_panel,
    draw_text,
)


def active_requests(system):
    """Include snoop and DMEM work between request and response transfers."""
    return sorted(
        (
            task
            for task in system.active_transactions
            if task.events
            and task.events[-1].completed_cycle is None
            and (
                task.events[-1].component in (EventComponent.BUS, EventComponent.MEMORY)
                or (
                    task.events[-1].component is EventComponent.CACHE
                    and task.events[-1].operation
                    in (
                        EventOperation.BUS_READ,
                        EventOperation.BUS_READ_EXCLUSIVE,
                        EventOperation.BUS_UPGRADE,
                    )
                )
            )
        ),
        key=lambda task: task.hart_id,
    )


def line_states(bus: SnoopBus, address: int) -> str:
    states = []
    for cache in bus.caches:
        tag, set_index, _ = cache.decode_address(address)
        state = CacheState.INVALID
        for line in cache.sets[set_index]:
            if line.valid and line.tag == tag:
                state = line.coherence_state
                break
        states.append(f"H{cache.hart_id}:{state.value}")
    return "  ".join(states)


def request_lines(system, task) -> list[str]:
    event = task.events[-1]
    address = DISPLAY_CONFIG.format_address(event.address)
    waiting = event.operation is EventOperation.WAIT
    phase = event_status(event)
    if waiting:
        phase = (
            "WAIT coherence line"
            if event.component is EventComponent.BUS
            else "WAIT DMEM range lock"
        )
    lines = [f"H{task.hart_id}  {phase}", f"address {address}", _request_context(task)]
    if waiting:
        start = _wait_start(task)
        lines += [
            f"waiting since {start} ({system.cycle - start} cycles)",
            "Retry each cycle; finish unknown",
        ]
    else:
        remaining = max(0, event.start_cycle + event.required_cycles - system.cycle)
        lines += [
            f"start {event.start_cycle}  delay {event.required_cycles}",
            f"remaining {remaining} cycles",
        ]
    if isinstance(system.bus, SnoopBus):
        lines.append("now " + line_states(system.bus, event.address))
    return lines


def draw_bus(surface, fonts, rect, system):
    """Draw a standalone Bus panel without retaining scroll state."""
    BusPanel(system).draw(surface, fonts, rect)


class BusPanel:
    def __init__(self, system):
        self.system = system
        self.position = ScrollPosition()
        self.rows = 1

    def lines(self):
        requests = active_requests(self.system)
        lines = []
        if not requests:
            lines.append(("Idle (no Bus / DMEM request)", DIM_TEXT))
        for task in requests:
            lines.extend(
                (text, HIGHLIGHT if index == 0 else TEXT)
                for index, text in enumerate(request_lines(self.system, task))
            )
            lines.append(("", TEXT))
        bus = self.system.bus
        if isinstance(bus, SnoopBus):
            lines.append((f"Reserved lines: {len(bus.busy_lines)}", DIM_TEXT))
            lines.extend(
                (DISPLAY_CONFIG.format_address(address), DIM_TEXT)
                for address in sorted(bus.busy_lines)
            )
        return lines

    @property
    def offset(self):
        return self.position.top

    @offset.setter
    def offset(self, value):
        self.position.top = value

    def scroll(self, delta, *, by_page=False):
        count = len(self.lines())
        self.position.resize(self.rows, count)
        self.position.move(delta, count, by_page=by_page)

    def draw(self, surface, fonts, rect):
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        x, y, width = rect.left + PADDING, rect.top + PADDING, rect.width - 2 * PADDING
        try:
            draw_text(surface, fonts.title, "BUS", (x, y), width=width)
            y += 27
            coherent = isinstance(self.system.bus, SnoopBus)
            mode = self.system.config.system.protocol if coherent else "No coherence"
            draw_text(surface, fonts.small, f"Concurrent / {mode}", (x, y), DIM_TEXT, width)
            y += LINE_HEIGHT
            y += 8
            footer_y = rect.bottom - PADDING - LINE_HEIGHT
            self.rows = max(1, (footer_y - y) // LINE_HEIGHT)
            lines = self.lines()
            self.position.resize(self.rows, len(lines))
            for text, color in lines[self.offset : self.offset + self.rows]:
                draw_text(surface, fonts.small, text, (x, y), color, width)
                y += LINE_HEIGHT
            draw_text(surface, fonts.small, "[↑↓]scroll [←→]page", (x, footer_y), DIM_TEXT, width)
        finally:
            surface.set_clip(clip)


def _request_context(task) -> str:
    for event in reversed(task.events):
        if event.component is EventComponent.BUS and event.operation is not EventOperation.WAIT:
            return f"via {event.operation.value} @ {DISPLAY_CONFIG.format_address(event.address)}"
    for event in task.events:
        if event.component is EventComponent.CACHE:
            return (
                f"request {event.operation.value} @ {DISPLAY_CONFIG.format_address(event.address)}"
            )
    return "No timed Bus transfer"


def _wait_start(task) -> int:
    current = task.events[-1]
    start = current.start_cycle
    for event in reversed(task.events):
        if (
            event.operation is not EventOperation.WAIT
            or event.component is not current.component
            or event.address != current.address
        ):
            break
        start = event.start_cycle
    return start
