"""Arrow keys scroll only the focused panel, without advancing the machine."""

from dataclasses import replace

import pygame
import pytest

from src.config import CacheConfig
from src.system import System
from src.ui.app import App
from src.ui.theme import Fonts
from tests.test_system import EXIT, STORE
from tests.test_ui_bus import coherent_system
from tests.test_ui_storage import storage_snapshot


@pytest.fixture
def scene(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    base = coherent_system([STORE, *EXIT], cores=4)
    config = replace(base.config, cache=CacheConfig(capacity_bytes=1024, line_size_bytes=16))
    system = System(config, base._loader)
    for hart in system.harts:
        hart.write_reg(1, system.config.dmem.base_address)
    system.step()
    app = App(system)
    for index in range(60):
        system.console.write_output(0, f"line {index}\n".encode())
    surface, fonts = pygame.Surface((800, 400)), Fonts()
    app.draw(surface, fonts)
    yield app, surface, fonts
    pygame.quit()


def offsets(app):
    memory = app.memory_panel
    return (
        tuple(panel.offset for panel in app.cache_panels),
        memory.page * memory.words_per_page + memory.row_offset,
        app.bus_panel.offset,
        app.terminal_panel.offset,
    )


@pytest.mark.parametrize("page,index", [(0, 0), ("DMEM", 1), ("BUS", 2), ("Terminal", 3)])
@pytest.mark.parametrize("by_page", [False, True])
def test_arrows_only_scroll_focused_panel(scene, page, index, by_page):
    app, surface, fonts = scene
    app.workspace.select(page)
    app.draw(surface, fonts)
    if page == "Terminal" and by_page:
        app.handle_key(pygame.K_HOME)
    before = offsets(app)
    machine = storage_snapshot(app.system)
    up, down = (pygame.K_LEFT, pygame.K_RIGHT) if by_page else (pygame.K_UP, pygame.K_DOWN)
    first, second = (up, down) if page == "Terminal" and not by_page else (down, up)
    app.handle_key(first)
    app.draw(surface, fonts)
    after = offsets(app)
    capacities = (
        app.cache_panels[0].visible_rows(app.workspace.cells(app.workspace.layout.groups()[0])[1]),
        app.memory_panel.words_per_page,
        app.bus_panel.rows,
        app.terminal_panel.rows,
    )
    step = capacities[index] if by_page else 1
    if page == "Terminal" and by_page:
        step = -step
    assert after[index] == ((step, 0, 0, 0) if page == 0 else before[index] + step)
    assert all(after[i] == before[i] for i in range(4) if i != index)
    app.handle_key(second)
    assert offsets(app) == before
    assert storage_snapshot(app.system) == machine


def test_hart_cell_and_mode_menu_do_not_scroll_cache(scene):
    app, surface, fonts = scene
    app.workspace.focused_cell = "hart"
    before = offsets(app)
    app.handle_key(pygame.K_DOWN)
    assert offsets(app) == before
    app.reset()
    app.handle_key(pygame.K_p)
    assert app.mode_selector.opened
    app.handle_key(pygame.K_DOWN)
    assert all(panel.offset == 0 for panel in app.cache_panels)


def test_memory_pages_keep_address_visible_across_resize_and_clamp(scene):
    app, surface, fonts = scene
    panel = app.memory_panel
    panel.home()
    panel.change_page(1)
    address = panel.rows()[0][0]
    panel.resize(pygame.Rect(0, 0, 960, 200))
    assert address in [row[0] for row in panel.rows()]
    panel.change_page(1000000)
    assert panel.rows()[-1][0] < app.system.dmem.end_address
    panel.change_page(-1000000)
    assert panel.rows()[0][0] == panel.base


def test_memory_brackets_no_longer_change_page(scene):
    app, surface, fonts = scene
    app.workspace.select("DMEM")
    app.draw(surface, fonts)
    for key in (pygame.K_LEFTBRACKET, pygame.K_RIGHTBRACKET):
        before = offsets(app)
        app.handle_key(key)
        assert offsets(app) == before
    app.handle_key(pygame.K_UP)
    assert app.memory_panel.page == 0
    app.memory_panel.change_page(1000000)
    app.handle_key(pygame.K_DOWN)
    assert app.memory_panel.page == app.memory_panel.page_count - 1


def test_bus_scrolling_includes_reserved_lines_and_clamps_after_completion(scene):
    app, surface, fonts = scene
    app.workspace.select("BUS")
    app.draw(surface, fonts)
    panel = app.bus_panel
    panel.scroll(10000)
    assert panel.offset == len(panel.lines()) - 1
    assert any(text.startswith("Reserved lines:") for text, _ in panel.lines())
    app.system.run()
    app.draw(surface, fonts)
    assert panel.offset < len(panel.lines())
    assert panel.lines()[0][0].startswith("Idle")
