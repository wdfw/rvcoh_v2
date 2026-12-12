"""Space short press, timed hold and release use the existing run speed."""

import pygame
import pytest

from src.ui.app import App, run_window
from src.ui.speed_control import MAX_SPEED
from tests.test_system import EXIT, NOP, make_system


@pytest.fixture
def timer(monkeypatch):
    now = [1000]
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now[0])
    return now


def test_short_press_steps_once_and_ignores_repeat(timer):
    app = App(make_system([NOP] * 20 + EXIT))
    app.handle_key(pygame.K_SPACE)
    for time in (1100, 1499, 1500):
        timer[0] = time
        app.handle_key(pygame.K_SPACE)
        app.update()
        assert app.system.cycle == 1 and not app.running
    app.release_space()
    timer[0] = 2000
    app.update()
    assert app.system.cycle == 1
    app.handle_key(pygame.K_SPACE)
    assert app.system.cycle == 2


@pytest.mark.parametrize(
    "speed,elapsed,frames,cycles",
    [
        (0.1, 1000, 10, 1),
        (1, 1000, 1, 1),
        (5, 200, 10, 10),
    ],
)
def test_hold_uses_current_speed_and_stops_on_release(timer, speed, elapsed, frames, cycles):
    app = App(make_system([NOP] * 30 + EXIT))
    app.speed = speed
    app.handle_key(pygame.K_SPACE)
    timer[0] = 1501
    for _ in range(frames):
        timer[0] += elapsed
        app.update()
    assert app.running and app.system.cycle == 1 + cycles
    app.release_space()
    app.update()
    assert not app.running and app.system.cycle == 1 + cycles
    assert app.speed_control.credit == 0


def test_hold_speed_can_change_and_does_not_inherit_credit(timer):
    app = App(make_system([NOP] * 30 + EXIT))
    app.speed_control.credit = 10
    app.handle_key(pygame.K_SPACE)
    timer[0] = 2500
    app.update()
    assert app.system.cycle == 2
    app.change_speed(1)
    timer[0] += 500
    app.update()
    assert app.system.cycle == 3


@pytest.mark.parametrize("action", ["reset", "enter"])
def test_control_keys_cancel_pending_hold(timer, action):
    app = App(make_system([NOP] * 30 + EXIT))
    app.handle_key(pygame.K_SPACE)
    if action == "reset":
        app.reset()
    else:
        app.toggle_run()
        app.toggle_run()
    cycle = app.system.cycle
    timer[0] = 2000
    app.update()
    assert app.space_pressed_at is None and app.system.cycle == cycle


def test_space_release_does_not_stop_enter_run(timer):
    app = App(make_system([NOP] * 30 + EXIT))
    app.press_space()
    app.toggle_run()
    app.release_space()
    timer[0] += 1000
    app.update()
    assert app.running and app.system.cycle == 2


@pytest.mark.parametrize("words", [EXIT, [NOP, 0xFFFFFFFF]])
def test_exit_or_error_cancels_hold(timer, words):
    app = App(make_system(words))
    app.speed = MAX_SPEED
    app.press_space()
    timer[0] = 2000
    app.update()
    assert app.system.finished or app.message
    assert not app.running and app.space_pressed_at is None
    cycle = app.system.cycle
    app.update()
    assert app.system.cycle == cycle and not app.running


@pytest.mark.parametrize("release", [pygame.KEYUP, pygame.WINDOWFOCUSLOST])
def test_window_routes_release_and_focus_loss(monkeypatch, timer, release):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    app = App(make_system([NOP] * 30 + EXIT))
    app.speed = MAX_SPEED
    frames = iter(
        [
            [pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE)],
            [],
            [pygame.event.Event(release, key=pygame.K_SPACE)],
            [pygame.event.Event(pygame.QUIT)],
        ]
    )

    def events():
        timer[0] += 501
        return next(frames)

    monkeypatch.setattr(pygame.event, "get", events)
    run_window(app, "Space hold test")
    assert app.system.cycle == 2
    assert not app.running and app.space_pressed_at is None
