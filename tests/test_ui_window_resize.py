"""Native resize events must never feed stale sizes/positions back to SDL."""

from unittest.mock import Mock

import pygame
import pytest

from src.ui import launcher, launcher_view, window


@pytest.fixture
def display(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield
    pygame.quit()


@pytest.mark.parametrize("target", ["launcher", "simulator"])
def test_move_and_resize_only_redraw_current_surface(display, monkeypatch, target):
    set_mode = Mock(wraps=pygame.display.set_mode)
    set_position = Mock()
    monkeypatch.setattr(pygame.display, "set_mode", set_mode)
    monkeypatch.setattr(pygame.display, "set_window_position", set_position)
    monkeypatch.setattr(pygame.time, "Clock", lambda: Mock())
    sizes = [(1120, 860), (1000, 700), (900, 650)]
    current = [pygame.Surface(sizes[0])]
    draws = []
    monkeypatch.setattr(pygame.display, "get_surface", lambda: current[0])
    batches = iter(
        [
            (
                sizes[1],
                [
                    pygame.event.Event(pygame.WINDOWMOVED, x=300, y=200),
                    pygame.event.Event(pygame.VIDEORESIZE, size=(1020, 720), w=1020, h=720),
                    pygame.event.Event(pygame.WINDOWRESIZED, x=1000, y=700),
                ],
            ),
            (
                sizes[2],
                [
                    pygame.event.Event(pygame.VIDEORESIZE, size=(910, 660), w=910, h=660),
                    pygame.event.Event(pygame.WINDOWSIZECHANGED, x=900, y=650),
                ],
            ),
            (sizes[2], [pygame.event.Event(pygame.QUIT)]),
        ]
    )

    def events():
        size, batch = next(batches)
        current[0] = pygame.Surface(size)
        return batch

    monkeypatch.setattr(pygame.event, "get", events)
    if target == "launcher":
        app = Mock(closed=False)
        app.close.side_effect = lambda: setattr(app, "closed", True)
        factory = Mock(return_value=app)
        factory.open_display = launcher.Launcher.open_display
        monkeypatch.setattr(launcher, "Launcher", factory)
        view = Mock()
        view.draw.side_effect = lambda surface: draws.append(surface.get_size())
        monkeypatch.setattr(launcher_view, "LauncherView", lambda app: view)
        launcher.main()
        assert draws == sizes
    else:
        app = Mock()
        app.draw.side_effect = lambda surface, fonts: draws.append(surface.get_size())
        window.run_window(app, "resize test")
        assert draws == sizes[1:]
    assert set_mode.call_count == 1  # Initial creation only; no resize feedback.
    set_position.assert_not_called()


def test_launcher_sets_native_minimum_size_once(display, monkeypatch):
    constraint = Mock()
    monkeypatch.setattr(launcher, "set_minimum_window_size", constraint)
    launcher.Launcher.open_display()
    constraint.assert_called_once_with((820, 620))
