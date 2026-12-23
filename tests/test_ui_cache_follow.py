"""Cache viewport follows requests until manual navigation disables tracking."""

from dataclasses import replace
from types import SimpleNamespace

import pygame
import pytest

from src.config import CacheConfig
from src.core.cache import CacheState
from src.core.event import Event, EventComponent, EventOperation
from src.memory.memory import DMEM_BASE
from src.system import System
from src.ui.app import App
from src.ui.theme import WINDOW_SIZE, Fonts
from tests.test_system import EXIT, STORE
from tests.test_ui_bus import coherent_system
from tests.test_ui_storage import storage_snapshot


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode(WINDOW_SIZE), Fonts()
    pygame.quit()


@pytest.fixture
def app():
    base = coherent_system([STORE, *EXIT])
    config = replace(base.config, cache=CacheConfig(capacity_bytes=1024, line_size_bytes=16))
    system = System(config, base._loader)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE + (24 + hart.hart_id) * 16)
    return App(system)


def request(index, component=EventComponent.CACHE):
    event = Event(
        1, component=component, operation=EventOperation.READ, address=DMEM_BASE + index * 16
    )
    return SimpleNamespace(events=[event])


def draw_panel(app, canvas, task):
    surface, fonts = canvas
    panel = app.cache_panels[0]
    rect = pygame.Rect(0, 0, 760, 240)
    panel.draw(surface, fonts, rect, task, True)
    return panel.visible_rows(rect)


def test_initial_follow_and_idle_preserve_last_position(app, canvas):
    panel = app.cache_panels[0]
    before = storage_snapshot(app.system)
    count = draw_panel(app, canvas, request(24))
    assert panel.follow_events and panel.offset <= 48 < panel.offset + count
    assert panel.position.row_offset == 0
    top = panel.offset
    for task in (None, request(0, EventComponent.CPU), SimpleNamespace(events=[])):
        draw_panel(app, canvas, task)
        assert panel.offset == top
    draw_panel(app, canvas, request(2))
    assert panel.offset <= 4 < panel.offset + count
    assert storage_snapshot(app.system) == before


@pytest.mark.parametrize("hart_id", [0, 1])
@pytest.mark.parametrize("following", [True, False])
def test_follow_label_names_panel_hart(app, canvas, monkeypatch, hart_id, following):
    from src.ui import cache_panel

    panel = app.cache_panels[hart_id]
    panel.follow_events = following
    texts = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *args: texts.append(args[2]))
    surface, fonts = canvas
    panel.draw(surface, fonts, pygame.Rect(0, 0, 760, 240), None, False)
    info = next(text for text in texts if "filter:" in text)
    assert info.endswith(f"follow: H{hart_id}" if following else "follow: off")


def test_follow_matching_way_and_snoop_changes(app, canvas):
    panel = app.cache_panels[0]
    tag, _, _ = panel.cache.decode_address(DMEM_BASE + 24 * 16)
    line = panel.cache.sets[24][1]
    panel.cache.before_line_update(line)
    line.tag, line.coherence_state = tag, CacheState.SHARED
    panel.remember()
    count = draw_panel(app, canvas, request(24))
    assert panel.offset <= 49 < panel.offset + count
    line = panel.cache.sets[3][1]
    panel.cache.before_line_update(line)
    line.coherence_state = CacheState.SHARED
    draw_panel(app, canvas, None)
    assert panel.offset <= 7 < panel.offset + count


@pytest.mark.parametrize(
    "key",
    [pygame.K_UP, pygame.K_DOWN, pygame.K_LEFT, pygame.K_RIGHT, pygame.K_PAGEUP, pygame.K_PAGEDOWN],
)
def test_manual_navigation_stops_follow_home_restores_only_selected(app, canvas, key):
    surface, fonts = canvas
    app.step()
    app.workspace.select(0)
    app.draw(surface, fonts)
    panel = app.cache_panels[0]
    before = storage_snapshot(app.system)
    app.memory_panel.change_page(1)
    memory_page = app.memory_panel.page
    app.handle_key(key)
    top = panel.offset
    assert not panel.follow_events
    draw_panel(app, canvas, request(1))
    assert panel.offset == top
    app.cache_panels[1].follow_events = False
    app.handle_key(pygame.K_HOME)
    count = draw_panel(app, canvas, request(1))
    assert panel.follow_events and panel.offset <= 2 < panel.offset + count
    assert not app.cache_panels[1].follow_events
    assert app.memory_panel.page == memory_page
    assert storage_snapshot(app.system) == before


def test_reset_restores_follow_and_other_cells_do_not_enable_it(app, canvas):
    surface, fonts = canvas
    app.draw(surface, fonts)
    for panel in app.cache_panels:
        panel.scroll(1, 4)
    for page, cell in [(0, "hart"), (0, "code"), ("BUS", None), ("DMEM", None)]:
        app.workspace.select(page)
        app.workspace.focused_cell = cell
        app.handle_key(pygame.K_HOME)
        assert all(not panel.follow_events for panel in app.cache_panels)
    app.reset()
    assert all(panel.follow_events and panel.offset == 0 for panel in app.cache_panels)


def test_valid_filter_and_small_viewport_remain_in_bounds(app, canvas):
    panel = app.cache_panels[0]
    panel.valid_only = True
    draw_panel(app, canvas, request(24))
    assert panel.offset == 0 and panel.rows() == []
    line = panel.cache.sets[24][1]
    panel.cache.before_line_update(line)
    line.coherence_state = CacheState.SHARED
    draw_panel(app, canvas, request(24))
    assert panel.offset == 0 and len(panel.rows()) == 1
    panel.valid_only = False
    surface, fonts = canvas
    panel.draw(surface, fonts, pygame.Rect(0, 0, 160, 60), request(31), True)
    assert panel.offset == 62


def test_real_requests_follow_across_cycles_without_machine_changes(app, canvas):
    surface, fonts = canvas
    app.step()
    panel = app.cache_panels[0]
    for _ in range(30):
        before = storage_snapshot(app.system)
        app.draw(surface, fonts)
        assert storage_snapshot(app.system) == before
        rows = panel.position.page_size
        assert panel.offset <= 48 < panel.offset + rows
        if app.system.finished:
            break
        app.step()
