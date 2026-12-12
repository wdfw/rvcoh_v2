"""Editable cycles/s limits, wall-clock pacing and bounded slow-machine work."""

from fractions import Fraction

import pygame
import pytest

from src.ui.app import App
from src.ui.speed_control import SpeedControl
from src.ui.theme import Fonts
from src.ui.window import handle_event
from tests.test_system import EXIT, NOP, make_system


@pytest.fixture
def timer(monkeypatch):
    now = [1000]
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now[0])
    return now


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode((1280, 720)), Fonts()
    pygame.quit()


@pytest.mark.parametrize(
    "value,direction,expected",
    [
        (0.1, -1, 0.1),
        (0.1, 1, 0.2),
        (0.9, 1, 1.0),
        (0.9, -1, 0.8),
        (1.0, -1, 0.9),
        (1.0, 1, 2.0),
        (2.0, -1, 1.0),
        (2.0, 1, 3.0),
        (5.5, -1, 4.5),
        (1.2, -1, 0.2),
        (1000, 1, 1000),
    ],
)
def test_plus_minus_ranges(value, direction, expected):
    control = SpeedControl()
    control.set_value(value)
    control.change(direction)
    assert control.value == expected


@pytest.mark.parametrize("value,expected", [(0, 0.1), (-3, 0.1), (1001, 1000), (12.34, 12.3)])
def test_speed_limits_and_one_decimal(value, expected):
    control = SpeedControl()
    control.set_value(value)
    assert control.value == expected


@pytest.mark.parametrize("rate", [0.1, 0.5, 1.0, 2.5, 1000.0])
@pytest.mark.parametrize("interval", [10, 20, 33])
def test_rate_is_per_second_not_per_frame(timer, rate, interval):
    control = SpeedControl()
    control.set_value(rate)
    cycles = 0
    for elapsed in range(interval, 10001, interval):
        cycles += control.cycles_due(1000 + elapsed)
    expected = int(Fraction(str(rate)) * elapsed / 1000)
    assert cycles == expected


def test_stall_does_not_accumulate_large_catchup_budget(timer):
    control = SpeedControl()
    control.set_value(1000)
    assert control.cycles_due(61000) == 34
    assert control.cycles_due(61000) == 0
    assert control.credit < 1


def test_run_pause_and_rate_change_do_not_inherit_paused_time(timer):
    app = App(make_system([NOP] * 50 + EXIT))
    app.speed = 1
    timer[0] = 50000
    app.toggle_run()
    app.update()
    assert app.system.cycle == 0
    timer[0] += 1000
    app.update()
    assert app.system.cycle == 1
    app.toggle_run()
    timer[0] += 10000
    app.update()
    app.speed = 2
    app.toggle_run()
    app.update()
    assert app.system.cycle == 1
    timer[0] += 500
    app.update()
    assert app.system.cycle == 2


def test_slow_steps_keep_ui_responsive_without_catchup(timer, monkeypatch):
    import src.ui.app as app_module

    app = App(make_system([NOP] * 100 + EXIT))
    app.speed = 1000
    app.toggle_run()
    elapsed = [0.0]
    monkeypatch.setattr(app_module, "perf_counter", lambda: elapsed[0])
    calls = []

    def slow_step():
        calls.append(1)
        elapsed[0] += 0.1

    monkeypatch.setattr(app, "step", slow_step)
    timer[0] += 1000
    app.update()
    assert len(calls) == 1
    assert app.speed_control.credit < 1


def test_input_commit_cancel_outside_click_and_shortcuts(canvas, timer):
    app = App(make_system([NOP] * 30 + EXIT))
    app.handle_click(app.speed_control.rect.center)
    assert app.speed_control.editing
    handle_event(app, pygame.event.Event(pygame.TEXTINPUT, text="123.46"))
    app.handle_key(pygame.K_RETURN)
    assert app.speed == 123.5 and not app.running
    app.handle_click(app.speed_control.rect.center)
    app.speed_control.input_text("0.5")
    assert app.handle_key(pygame.K_ESCAPE)
    assert app.speed == 123.5
    app.handle_click(app.speed_control.rect.center)
    app.speed_control.input_text("0.5")
    app.handle_click((10, 10))
    assert app.speed == 0.5 and not app.speed_control.editing
    app.handle_key(pygame.K_PLUS)
    assert app.speed == 0.6
    app.draw(*canvas)
    assert app.system.cycle == 0


@pytest.mark.parametrize("text", ["", ".", "--1", "1.2.3"])
def test_invalid_external_input_keeps_existing_value(canvas, text):
    control = SpeedControl()
    control.begin_edit()
    control.text = text
    control.commit()
    assert control.value == 100.0 and not control.editing


def test_edit_selection_backspace_and_focus_loss(canvas, timer):
    app = App(make_system(EXIT))
    app.handle_click(app.speed_control.rect.center)
    app.handle_key(pygame.K_BACKSPACE)
    assert app.speed_control.text == ""
    app.speed_control.input_text("12.3")
    app.handle_key(pygame.K_BACKSPACE)
    assert app.speed_control.text == "12."
    app.handle_key(pygame.K_4)
    assert app.selected == 0
    handle_event(app, pygame.event.Event(pygame.WINDOWFOCUSLOST))
    assert not app.speed_control.editing and app.speed == 100.0


def test_default_speed_is_100_cycles_per_second(timer):
    control = SpeedControl()
    assert control.value == 100.0
    assert sum(control.cycles_due(1000 + delta) for delta in range(10, 1001, 10)) == 100
