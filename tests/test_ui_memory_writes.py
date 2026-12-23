"""DMEM request ranges share the IMEM per-Hart background colors."""

from types import SimpleNamespace

import pygame
import pytest

from src.core.atomic import AtomicOperation
from src.core.event import Event, EventComponent, EventOperation
from src.memory.memory import DMEM_BASE
from src.ui.app import App
from src.ui.memory_panel import MemoryPanel
from src.ui.theme import HART_COLORS, HIGHLIGHT, LINE_HEIGHT, PADDING, PANEL
from tests.test_cache import run
from tests.test_system import EXIT, LOAD, STORE, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401
from tests.test_ui_cache_updated import cache_app


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("instruction", [LOAD, STORE])
def test_live_accesses_split_background_and_clear_on_completion(canvas, cores, instruction):  # noqa: F811
    surface, fonts = canvas
    system = make_system([instruction, *EXIT], cores=cores)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    panel = MemoryPanel(system)
    assert panel.active_accesses() == []
    system.run(3)
    assert panel.active_accesses() == [(DMEM_BASE, DMEM_BASE + 4, i) for i in range(cores)]
    before = snapshot(system)
    rect = pygame.Rect(0, 0, 400, 300)
    panel.draw(surface, fonts, rect)
    width = rect.w - 2 * PADDING - 4
    y = PADDING + 24 + 3 * LINE_HEIGHT + LINE_HEIGHT - 1
    for i in range(cores):
        x = PADDING + (width * i // cores + width * (i + 1) // cores) // 2
        assert surface.get_at((x, y))[:3] == HART_COLORS[i]
    assert snapshot(system) == before
    assert system.dmem.peek(DMEM_BASE, 4) == 0
    system.run(3)
    assert system.dmem.peek(DMEM_BASE, 4) == (42 if instruction == STORE else 0)
    assert panel.active_accesses() == []
    panel.draw(surface, fonts, rect)
    assert surface.get_at((200, y))[:3] == PANEL
    system.reset()
    assert panel.active_accesses() == []


@pytest.mark.parametrize("offset,size,rows", [(1, 1, [0]), (3, 2, [0, 1]), (0, 16, [0, 1, 2, 3])])
def test_write_range_covers_only_overlapping_words(canvas, offset, size, rows):  # noqa: F811
    surface, fonts = canvas
    system = make_system(EXIT)
    task = system.dmem.request_write(DMEM_BASE + offset, bytes(size), size, write_byte=True)
    event = next(task)
    system.active_transactions = [SimpleNamespace(hart_id=2, events=[event])]
    try:
        panel = MemoryPanel(system)
        panel.draw(surface, fonts, pygame.Rect(0, 0, 600, 300))
        assert panel.columns == 2
        y = PADDING + 24 + 3 * LINE_HEIGHT + LINE_HEIGHT - 1
        for row in range(5):
            color = HART_COLORS[2] if row in rows else PANEL
            assert surface.get_at((200, y + row * LINE_HEIGHT))[:3] == color
            assert surface.get_at((500, y + row * LINE_HEIGHT))[:3] == PANEL
    finally:
        system.active_transactions.clear()
        task.close()


@pytest.mark.parametrize("component", list(EventComponent))
@pytest.mark.parametrize("operation", list(EventOperation))
def test_only_memory_access_requests_are_colored(component, operation):
    event = Event(3, component=component, operation=operation, address=DMEM_BASE, size=4)
    system = make_system(EXIT)
    system.active_transactions = [SimpleNamespace(hart_id=1, events=[event])]
    panel = MemoryPanel(system)
    expected = component is EventComponent.MEMORY and operation in (
        EventOperation.READ,
        EventOperation.WRITE,
        EventOperation.ATOMIC,
        EventOperation.LOAD_RESERVED,
        EventOperation.STORE_CONDITIONAL,
    )
    assert bool(panel.active_accesses()) is expected
    event.start(0)
    event.done(3)
    assert panel.active_accesses() == []


@pytest.mark.parametrize("atomic", [False, True])
def test_peer_writeback_uses_data_owner_not_requester(atomic):
    app = cache_app(protocol="MSI")
    system = app.system
    run(system.caches[0].request_write(DMEM_BASE, 42, 4))
    assert system.dmem.peek(DMEM_BASE, 4) == 0
    panel = MemoryPanel(system)
    assert panel.active_accesses() == []  # Cache-only write has not reached DMEM.
    task = (
        system.bus.request_atomic(DMEM_BASE, AtomicOperation.ADD, 1)
        if atomic
        else system.caches[1].request_read(DMEM_BASE, 4)
    )
    writes = []
    try:
        for event in task:
            system.active_transactions = [SimpleNamespace(hart_id=1, events=[event])]
            writes.extend(panel.active_accesses())
        assert writes[0] == (DMEM_BASE, DMEM_BASE + system.caches[0].config.line_size_bytes, 0)
        if atomic:
            assert writes[1:] == [(DMEM_BASE, DMEM_BASE + 4, 1)]
        else:
            assert len(writes) == 1
        assert system.dmem.peek(DMEM_BASE, 4) == (43 if atomic else 42)
    finally:
        system.active_transactions.clear()
        task.close()


@pytest.mark.parametrize("latency", [0, 3])
@pytest.mark.parametrize("instruction,value", [(STORE, 42), (STORE, 0), (LOAD, 42)])
def test_yellow_outline_only_on_changed_cycle(canvas, latency, instruction, value):  # noqa: F811
    surface, fonts = canvas
    system = make_system([instruction, *EXIT], memory=latency, bus=0)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.harts[0].write_reg(2, value)
    app = App(system)
    # No DMEM drawing until after the commit: hidden tabs must not miss changes.
    for _ in range(1 + latency):
        app.step()
    panel = app.memory_panel
    changed = instruction == STORE and value != 0
    assert panel.changed_words == ({DMEM_BASE} if changed else set())
    rect = pygame.Rect(0, 0, 400, 300)
    for _ in range(2):
        panel.draw(surface, fonts, rect)
        pixel = surface.get_at((200, PADDING + 24 + 3 * LINE_HEIGHT))[:3]
        assert (pixel == HIGHLIGHT) is changed
    app.step()
    assert panel.changed_words == set()
    app.reset()
    assert panel.changed_words == set() and panel.changed_cycle is None


def test_change_tracking_captures_actual_bytes_atomic_and_sc():
    memory = make_system(EXIT).dmem
    with memory.track_changes() as changes:
        memory.write(DMEM_BASE + 3, b"\x01\x00\x02", 3, write_byte=True)
        assert changes == {DMEM_BASE + 3, DMEM_BASE + 5}
    assert memory._changes is None
    with memory.track_changes() as changes:
        run(memory.request_atomic(DMEM_BASE + 8, AtomicOperation.ADD, 0))
        run(memory.request_store_conditional(DMEM_BASE + 8, 42, 0))
        assert changes == set()  # Unchanged AMO and failed SC.
        run(memory.request_load_reserved(DMEM_BASE + 8, 0))
        run(memory.request_store_conditional(DMEM_BASE + 8, 42, 0))
        assert changes == {DMEM_BASE + 8}
    panel = MemoryPanel(make_system(EXIT))
    panel.record_changes({DMEM_BASE + 3, DMEM_BASE + 5}, 1)
    assert panel.changed_words == {DMEM_BASE, DMEM_BASE + 4}


def test_read_write_colors_and_change_outline_coexist(canvas):  # noqa: F811
    surface, fonts = canvas
    system = make_system(EXIT)
    system.active_transactions = [
        SimpleNamespace(
            hart_id=hart_id,
            events=[
                Event(
                    3,
                    component=EventComponent.MEMORY,
                    operation=operation,
                    address=DMEM_BASE,
                    size=4,
                )
            ],
        )
        for hart_id, operation in [(0, EventOperation.READ), (3, EventOperation.WRITE)]
    ]
    panel = MemoryPanel(system)
    panel.record_changes({DMEM_BASE}, system.cycle)
    panel.draw(surface, fonts, pygame.Rect(0, 0, 400, 300))
    y = PADDING + 24 + 3 * LINE_HEIGHT
    assert surface.get_at((150, y + LINE_HEIGHT - 2))[:3] == HART_COLORS[0]
    assert surface.get_at((300, y + LINE_HEIGHT - 2))[:3] == HART_COLORS[3]
    assert surface.get_at((200, y))[:3] == HIGHLIGHT
    assert surface.get_at((200, y + LINE_HEIGHT - 1))[:3] == HIGHLIGHT


def test_change_tracking_is_released_on_failure():
    memory = make_system(EXIT).dmem
    with pytest.raises(RuntimeError), memory.track_changes() as changes:
        memory.write(DMEM_BASE, 42, 4)
        raise RuntimeError("test")
    assert changes == {DMEM_BASE}
    assert memory._changes is None


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_dmem_legend_matches_configured_hart_colors(canvas, monkeypatch, cores):  # noqa: F811
    from src.ui import memory_panel

    surface, fonts = canvas
    calls = []
    monkeypatch.setattr(memory_panel, "draw_text", lambda *a, **kw: calls.append(a))
    panel = MemoryPanel(make_system(EXIT, cores=cores))
    panel.draw(surface, fonts, pygame.Rect(0, 0, 400, 300))
    legends = [call for call in calls if call[2] in ("H0", "H1", "H2", "H3")]
    assert len(legends) == cores
    for i, call in enumerate(legends):
        assert call[2] == f"H{i}"
        assert call[3] == (PADDING + i * ((400 - 2 * PADDING) // cores), PADDING + 24)
        assert call[4] == HART_COLORS[i]
