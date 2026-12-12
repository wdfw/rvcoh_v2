"""Hex/decimal changes only the selected Hart registers or DMEM data cell."""

import pygame
import pytest

from src.ui import hart_panel, memory_panel
from src.ui.app import App
from src.ui.theme import Fonts
from tests.test_system import EXIT, NOP
from tests.test_ui import snapshot
from tests.test_ui_bus import coherent_system


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode((1280, 720)), Fonts()
    pygame.quit()


def click_cell(app, page, cell):
    app.workspace.select(page)
    group = app.workspace.layout.focused
    rect = (
        app.workspace.cells(group)[0 if cell == "hart" else 1]
        if isinstance(page, int)
        else group.content
    )
    app.handle_click(rect.center)
    app.workspace.mouse_up(rect.center)


def test_each_hart_and_dmem_keep_separate_formats(canvas):
    app = App(coherent_system([NOP, *EXIT]))
    before = snapshot(app.system)
    click_cell(app, 0, "hart")
    app.handle_key(pygame.K_h)
    assert app.hart_decimal == [True, False] and not app.memory_decimal
    click_cell(app, 1, "hart")
    assert app._selected_number_base() == "hex"
    app.handle_key(pygame.K_h)
    assert app.hart_decimal == [True, True]
    click_cell(app, "DMEM", "content")
    app.handle_key(pygame.K_h)
    assert app.memory_decimal and app.hart_decimal == [True, True]
    click_cell(app, 0, "hart")
    app.handle_key(pygame.K_h)
    assert app.hart_decimal == [False, True] and app.memory_decimal
    app.draw(*canvas)
    assert snapshot(app.system) == before


@pytest.mark.parametrize("target", ["page", "cache", "BUS"])
def test_other_selections_do_not_change_formats(canvas, target):
    app = App(coherent_system(EXIT))
    app.hart_decimal[0] = True
    app.memory_decimal = True
    if target == "page":
        app.workspace.select(0)
    elif target == "cache":
        click_cell(app, 0, "cache")
    else:
        click_cell(app, "BUS", "content")
    app.handle_key(pygame.K_h)
    assert app.hart_decimal == [True, False] and app.memory_decimal
    assert app._selected_number_base() == "--"


def test_dmem_converts_data_not_addresses(canvas, monkeypatch):
    app = App(coherent_system(EXIT))
    address = app.memory_panel.base
    app.system.dmem.write(address, 42, 4)
    calls = []
    monkeypatch.setattr(memory_panel, "draw_text", lambda *args, **kwargs: calls.append(args[2]))
    click_cell(app, "DMEM", "content")
    app.draw(*canvas)
    assert "0000002a" in calls and f"{address:08x}" in calls
    calls.clear()
    app.handle_key(pygame.K_h)
    app.draw(*canvas)
    assert "42" in calls and "0000002a" not in calls
    assert f"{address:08x}" in calls
    assert app.hart_decimal == [False, False]


def test_hart_changes_registers_not_pc_instruction_or_cache(canvas, monkeypatch):
    app = App(coherent_system(EXIT))
    app.system.harts[0].write_reg(5, 0x80000000)
    calls, cache_formats = [], []
    monkeypatch.setattr(hart_panel, "draw_text", lambda *args, **kwargs: calls.append(args[2]))
    monkeypatch.setattr(app.cache_panels[0], "draw", lambda *args: cache_formats.append(args[4]))
    click_cell(app, 0, "hart")
    app.draw(*canvas)
    headings = [text for text in calls if text.startswith(("PC ", "next:"))]
    assert any("t0 80000000" in text for text in calls)
    calls.clear()
    app.handle_key(pygame.K_h)
    app.draw(*canvas)
    assert any("t0 -2147483648" in text for text in calls)
    assert headings == [text for text in calls if text.startswith(("PC ", "next:"))]
    assert cache_formats == [False, False]
    assert not app.memory_decimal


def test_reset_and_mode_switch_preserve_per_cell_preferences(canvas):
    app = App(coherent_system(EXIT))
    click_cell(app, 0, "hart")
    app.handle_key(pygame.K_h)
    click_cell(app, "DMEM", "content")
    app.handle_key(pygame.K_h)
    app.step()
    app.reset()
    app.change_mode("No cache")
    assert app.hart_decimal == [True, False] and app.memory_decimal
    app.draw(*canvas)
