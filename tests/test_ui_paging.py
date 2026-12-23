"""Page starts stay anchored when row scrolling crosses a page boundary."""

import pygame
import pytest

from src.ui.scroll_position import ScrollPosition
from tests.test_ui_code_cell import code_app, select_code
from tests.test_ui_scroll import scene  # noqa: F401


@pytest.mark.parametrize("size", [1, 7, 10, 32])
def test_fixed_boundaries_relative_offsets_and_partial_last_page(size):
    position = ScrollPosition()
    count = size * 3 + 1
    position.resize(size, count)
    position.move(size - 1, count)
    assert (position.page, position.row_offset) == (0, size - 1)
    position.move(1, count)
    assert (position.page, position.row_offset) == (1, 0)
    position.move(-1, count)
    assert (position.page, position.row_offset) == (0, size - 1)
    position.move(1, count, by_page=True)
    assert position.top == size and position.row_offset == 0
    position.move(100, count, by_page=True)
    assert position.top == size * 3
    position.move(-1, count, by_page=True)
    assert position.top == size * 2


def panel_position(app, page):
    if page == "DMEM":
        panel = app.memory_panel
        return panel.page, panel.row_offset, panel.words_per_page
    if page == "BUS":
        position = app.bus_panel.position
    elif page == "Terminal":
        position = app.terminal_panel.position
    elif page == "Code":
        position = app.source_panels[0].position
    else:
        position = app.cache_panels[0].position
    return position.page, position.row_offset, position.page_size


@pytest.mark.parametrize("page", ["DMEM", "BUS", "Terminal", "Cache", "Code"])
def test_arrows_snap_pages_and_scroll_updates_page(scene, page):  # noqa: F811
    app, surface, fonts = scene
    if page == "Code":
        app = code_app()
        app.draw(surface, fonts)
        select_code(app, 0)
        app.source_panels[0].scroll(-10000)
    else:
        app.workspace.select(0 if page == "Cache" else page)
        app.draw(surface, fonts)
        if page == "Terminal":
            app.handle_key(pygame.K_HOME)
    app.handle_key(pygame.K_DOWN)
    app.handle_key(pygame.K_RIGHT)
    current, relative, size = panel_position(app, page)
    assert relative == 0
    app.handle_key(pygame.K_LEFT)
    assert panel_position(app, page) == (current - 1, 0, size)
    for _ in range(size):
        app.handle_key(pygame.K_DOWN)
    assert panel_position(app, page) == (current, 0, size)
    app.handle_key(pygame.K_UP)
    assert panel_position(app, page) == (current - 1, size - 1, size)
    app.draw(surface, fonts)
    assert panel_position(app, page) == (current - 1, size - 1, size)


def test_terminal_manual_position_does_not_shift_on_new_output(scene):  # noqa: F811
    app, surface, fonts = scene
    app.workspace.select("Terminal")
    app.draw(surface, fonts)
    app.handle_key(pygame.K_LEFT)
    before = panel_position(app, "Terminal")
    app.system.console.write_output(0, b"new output\n")
    app.draw(surface, fonts)
    assert panel_position(app, "Terminal") == before
    app.handle_key(pygame.K_END)
    app.draw(surface, fonts)
    panel = app.terminal_panel
    assert panel.position.top == len(panel.lines()) - panel.rows


def test_resize_preserves_top_and_recalculates_relative_position():
    position = ScrollPosition()
    position.resize(10, 100)
    position.move(24, 100)
    position.resize(7, 100)
    assert position.top == 24
    assert (position.page, position.row_offset) == (3, 3)
    position.resize(7, 0)
    assert position.top == 0
