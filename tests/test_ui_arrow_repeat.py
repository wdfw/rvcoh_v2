"""Held arrows navigate repeatedly without repeating simulator actions."""

import pygame
import pytest

from src.ui.app import App
from src.ui.arrow_repeat import ARROW_KEYS, REPEAT_DELAY_MS, REPEAT_INTERVAL_MS, ArrowRepeat
from src.ui.window import handle_event
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401


@pytest.fixture
def timer(monkeypatch):
    ticks = [1000]
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: ticks[0])
    monkeypatch.setattr(pygame.key, "get_mods", lambda: 0)
    return ticks


def event(kind, key):
    return pygame.event.Event(kind, key=key, mod=0)


@pytest.mark.parametrize("key", ARROW_KEYS)
def test_repeat_delay_interval_release_and_no_backlog(key):
    repeat = ArrowRepeat()
    assert repeat.press(key, 1000)
    assert repeat.poll(1000 + REPEAT_DELAY_MS - 1) is None
    assert not repeat.press(key, 1100)
    assert repeat.poll(1000 + REPEAT_DELAY_MS) == key
    assert repeat.poll(1000 + REPEAT_DELAY_MS + REPEAT_INTERVAL_MS - 1) is None
    assert repeat.poll(1000 + REPEAT_DELAY_MS + REPEAT_INTERVAL_MS) == key
    assert repeat.poll(60000) == key
    assert repeat.poll(60000) is None
    repeat.release(key)
    assert repeat.poll(70000) is None


@pytest.mark.parametrize("key", ARROW_KEYS)
def test_hold_navigates_only_current_panel_without_advancing(canvas, timer, key):  # noqa: F811
    app = App(make_system([NOP] * 80 + EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    panel = app.memory_panel
    panel.page = 5
    before = snapshot(app.system)
    start = panel.page * panel.words_per_page
    direction = -1 if key in (pygame.K_LEFT, pygame.K_UP) else 1
    step = panel.words_per_page if key in (pygame.K_LEFT, pygame.K_RIGHT) else 1
    assert handle_event(app, event(pygame.KEYDOWN, key))
    assert panel.page * panel.words_per_page + panel.row_offset == start + direction * step
    timer[0] += REPEAT_DELAY_MS - 1
    app.update()
    assert panel.page * panel.words_per_page + panel.row_offset == start + direction * step
    timer[0] += 1
    app.update()
    for _ in range(2):
        timer[0] += REPEAT_INTERVAL_MS
        app.update()
    assert panel.page * panel.words_per_page + panel.row_offset == start + 4 * direction * step
    handle_event(app, event(pygame.KEYUP, key))
    timer[0] += 2000
    app.update()
    assert panel.page * panel.words_per_page + panel.row_offset == start + 4 * direction * step
    assert snapshot(app.system) == before


def test_quick_tap_and_os_duplicates_do_not_repeat(canvas, timer):  # noqa: F811
    app = App(make_system(EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    handle_event(app, event(pygame.KEYDOWN, pygame.K_DOWN))
    handle_event(app, event(pygame.KEYDOWN, pygame.K_DOWN))
    handle_event(app, event(pygame.KEYUP, pygame.K_DOWN))
    timer[0] += 1000
    app.update()
    assert app.memory_panel.row_offset == 1


@pytest.mark.parametrize("stop", ["focus", "click", "reset"])
def test_focus_change_click_and_reset_stop_repeat(canvas, timer, stop):  # noqa: F811
    app = App(make_system(EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    handle_event(app, event(pygame.KEYDOWN, pygame.K_DOWN))
    if stop == "focus":
        handle_event(app, pygame.event.Event(pygame.WINDOWFOCUSLOST))
    elif stop == "click":
        handle_event(app, pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(10, 10)))
    else:
        app.reset()
    offset = app.memory_panel.row_offset
    timer[0] += 1000
    app.update()
    assert app.memory_panel.row_offset == offset and app.arrow_repeat.key is None


def test_input_cursor_repeats_without_scrolling_storage(canvas, timer):  # noqa: F811
    app = App(make_system(EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    control = app.memory_panel.goto
    app.handle_click(control.field.center)
    app.input_text("80000000")
    handle_event(app, event(pygame.KEYDOWN, pygame.K_LEFT))
    timer[0] += REPEAT_DELAY_MS
    app.update()
    assert control.entry.cursor == 6 and control.entry.anchor == 6
    assert app.memory_panel.row_offset == 0 and app.system.cycle == 0
    handle_event(app, event(pygame.KEYUP, pygame.K_LEFT))


def test_menu_receives_repeats_and_keyup_stops_even_while_open(canvas, timer, monkeypatch):  # noqa: F811
    app = App(make_system(EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    control = app.memory_panel.goto
    app.handle_click(control.field.center)
    app.input_text("80000000")
    control.entry.anchor = 0
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: "1")
    app.open_edit_menu(control.field.center)
    app.draw(*canvas)
    handle_event(app, event(pygame.KEYDOWN, pygame.K_DOWN))
    first = app.edit_menu.index
    timer[0] += REPEAT_DELAY_MS
    app.update()
    assert app.edit_menu.index == (first + 1) % 3
    handle_event(app, event(pygame.KEYUP, pygame.K_DOWN))
    last = app.edit_menu.index
    timer[0] += 1000
    app.update()
    assert app.edit_menu.index == last and app.memory_panel.row_offset == 0


def test_changing_direction_restarts_delay_and_release_of_old_key_does_not_cancel():
    repeat = ArrowRepeat()
    repeat.press(pygame.K_DOWN, 0)
    repeat.press(pygame.K_UP, 100)
    repeat.release(pygame.K_DOWN)
    assert repeat.poll(100 + REPEAT_DELAY_MS - 1) is None
    assert repeat.poll(100 + REPEAT_DELAY_MS) == pygame.K_UP
