"""Per-line update cycles are retained across frames, hidden tabs and idle cycles."""

from dataclasses import replace
from types import SimpleNamespace

import pygame
import pytest

from src.core.cache import CacheState, CacheStatus
from src.core.event import Event, EventComponent, EventOperation
from src.memory.memory import DMEM_BASE
from src.system import System
from src.ui import cache_panel
from src.ui.app import App
from src.ui.cache_panel import UPDATED_LEFT, CachePanel
from src.ui.theme import BORDER, HIT_ROW, LINE_HEIGHT, MISS_ROW, PADDING, PANEL
from tests.test_system import EXIT, LOAD, NOP, STORE, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401


def cache_app(protocol="NONE", cores=2):
    base = make_system([LOAD, STORE, NOP, NOP, *EXIT], cores=cores)
    config = replace(
        base.config, system=replace(base.config.system, use_cache=True, protocol=protocol)
    )
    app = App(System(config, base.loader))
    for hart in app.system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42 + hart.hart_id)
    return app


@pytest.mark.parametrize(
    "status,color",
    [
        (CacheStatus.HIT, HIT_ROW),
        (CacheStatus.MISS, MISS_ROW),
        (CacheStatus.UPGRADE, BORDER),
    ],
)
def test_target_set_background_matches_status(canvas, status, color):  # noqa: F811
    surface, fonts = canvas
    panel = cache_app().cache_panels[0]
    panel.cache.status = status
    task = SimpleNamespace(
        events=[
            Event(
                0, component=EventComponent.CACHE, operation=EventOperation.READ, address=DMEM_BASE
            )
        ]
    )
    rect = pygame.Rect(0, 0, 700, 300)
    panel.draw(surface, fonts, rect, task, False)
    x = rect.right - PADDING - 2
    first_row = PADDING + 5 * LINE_HEIGHT
    for way in range(panel.cache.config.associativity):
        assert surface.get_at((x, first_row + way * LINE_HEIGHT + 8))[:3] == color
    assert (
        surface.get_at((x, first_row + panel.cache.config.associativity * LINE_HEIGHT + 8))[:3]
        == PANEL
    )


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_every_cycle_records_hidden_cache_changes_without_drawing(protocol):
    app = cache_app(protocol)
    app.workspace.select("BUS")
    expected = [dict.fromkeys(panel.updated_cycles) for panel in app.cache_panels]
    for _ in range(300):
        previous = [
            {
                (i, w): CachePanel._snapshot(line)
                for i, ways in enumerate(cache.sets)
                for w, line in enumerate(ways)
            }
            for cache in app.system.caches
        ]
        app.step()
        for index, panel in enumerate(app.cache_panels):
            for i, ways in enumerate(panel.cache.sets):
                for w, line in enumerate(ways):
                    if previous[index][i, w] != CachePanel._snapshot(line):
                        expected[index][i, w] = app.system.cycle
            assert panel.updated_cycles == expected[index]
        assert not app.message
        if app.system.finished:
            break
    assert app.system.finished
    assert all(any(cycle is not None for cycle in item.values()) for item in expected)
    assert all(len(panel.updated_cycles) == 64 for panel in app.cache_panels)
    saved = [panel.updated_cycles.copy() for panel in app.cache_panels]
    app.step()
    assert [panel.updated_cycles for panel in app.cache_panels] == saved
    app.reset()
    assert all(
        cycle is None for panel in app.cache_panels for cycle in panel.updated_cycles.values()
    )


def test_data_tag_valid_dirty_and_snoop_state_changes():
    panel = cache_app().cache_panels[0]
    line = panel.cache.sets[0][0]
    for cycle, name, value in [
        (0, "valid", True),
        (1, "tag", 5),
        (2, "dirty", True),
        (3, "data", bytearray([1] * 16)),
        (4, "valid", False),
    ]:
        panel.remember()
        panel.cache.before_line_update(line)
        setattr(line, name, value)
        panel.record_updates(cycle)
        assert panel.updated_cycles[0, 0] == cycle
        assert panel.updated_cycles[0, 1] is None
        panel.remember()
        panel.record_updates(cycle + 10)
        assert panel.updated_cycles[0, 0] == cycle
    panel = cache_app("MSI").cache_panels[1]
    line = panel.cache.sets[0][0]
    panel.cache.before_line_update(line)
    line.coherence_state = CacheState.SHARED
    panel.remember()
    panel.cache.before_line_update(line)
    line.coherence_state = CacheState.INVALID
    panel.record_updates(27)
    assert panel.updated_cycles[0, 0] == 27


def test_update_cycle_display_persists_and_drawing_is_readonly(canvas, monkeypatch):  # noqa: F811
    surface, fonts = canvas
    app = cache_app()
    panel = app.cache_panels[0]
    line = panel.cache.sets[0][0]
    panel.cache.before_line_update(line)
    line.valid = True
    panel.record_updates(123)
    panel.remember()
    calls = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *a, **kw: calls.append(a))
    before = snapshot(app.system)
    metadata = panel.updated_cycles.copy()
    for _ in range(3):
        panel.draw(surface, fonts, pygame.Rect(0, 0, 700, 250), None, False)
    assert any(call[2] == "Updated" for call in calls)
    assert any(call[2] == "123" and call[3][0] == 8 + UPDATED_LEFT for call in calls)
    assert any(call[2] == "-" and call[3][0] == 8 + UPDATED_LEFT for call in calls)
    assert panel.updated_cycles == metadata
    assert snapshot(app.system) == before


def test_address_breakdown_uses_byte_address_not_aligned_bus_address():
    panel = cache_app().cache_panels[0]
    task = SimpleNamespace(
        events=[
            Event(
                0, component=EventComponent.CACHE, operation=EventOperation.READ, address=0x8000FFE4
            ),
            Event(
                1, component=EventComponent.BUS, operation=EventOperation.READ, address=0x8000FFE0
            ),
        ]
    )
    assert panel._address_text(task) == "add: 0x8000ffe4 │ Tag: 0040007f │ Set: 30 │ Offset: 04"
    panel.show_address = True
    assert "Tag: 0040007f" in panel._address_text(task)
    task.events.append(Event(1, component=EventComponent.CPU, address=0))
    assert panel._address_text(task) == "add: ---------- │ Tag: -------- │ Set: -- │ Offset: --"
    assert panel._address_text(None) == panel._address_text(task)


@pytest.mark.parametrize("address", [0, 4, 0x80000010, 0x8000FFE4, 0xFFFFFFFF])
def test_address_breakdown_has_constant_width_and_separator_positions(address):
    panel = cache_app().cache_panels[0]
    blank = panel._address_text(None)
    task = SimpleNamespace(events=[Event(0, component=EventComponent.CACHE, address=address)])
    text = panel._address_text(task)
    assert len(text) == len(blank)
    assert [i for i, char in enumerate(text) if char == "│"] == [
        i for i, char in enumerate(blank) if char == "│"
    ]


@pytest.mark.parametrize("sets,line_size", [(1, 4), (128, 64), (1024, 128)])
def test_address_widths_are_derived_once_from_cache_geometry(sets, line_size):
    app = cache_app()
    config = replace(
        app.system.config,
        cache=replace(
            app.system.config.cache,
            capacity_bytes=sets * 2 * line_size,
            line_size_bytes=line_size,
            associativity=2,
        ),
    )
    system = System(config, app.system.loader)
    panel = CachePanel(system.caches[0], system.image.symbols)
    assert panel.address_widths == (10, 8, len(str(sets - 1)), len(str(line_size - 1)))
    blank = panel._address_text(None)
    for address in (0, sets * line_size - 1):
        task = SimpleNamespace(events=[Event(0, component=EventComponent.CACHE, address=address)])
        assert len(panel._address_text(task)) == len(blank)


def test_address_row_is_below_status_and_above_columns(canvas, monkeypatch):  # noqa: F811
    surface, fonts = canvas
    panel = cache_app().cache_panels[0]
    task = SimpleNamespace(
        events=[
            Event(
                0, component=EventComponent.CACHE, operation=EventOperation.READ, address=0x8000FFE4
            )
        ]
    )
    rect = pygame.Rect(0, 0, 700, 260)
    calls = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *a, **kw: calls.append(a))
    panel.draw(surface, fonts, rect, task, False)
    detail = next(call for call in calls if call[2].startswith("add:"))
    columns = next(call for call in calls if call[2] == "set")
    status = next(call for call in calls if "CACHE / READ" in call[2])
    assert detail[3][1] == status[3][1] + LINE_HEIGHT == PADDING + 3 * LINE_HEIGHT
    assert columns[3][1] == detail[3][1] + LINE_HEIGHT
    from src.ui.goto_control import GOTO_HEIGHT

    assert panel.visible_rows(rect) == (rect.h - 2 * PADDING - GOTO_HEIGHT) // LINE_HEIGHT - 7
