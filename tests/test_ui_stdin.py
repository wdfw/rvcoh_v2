"""Selected stdin routing and keyboard isolation in the live Pygame terminal."""

import pygame
import pytest

from src.ui.app import App
from src.ui.window import handle_event
from tests.test_stdin import input_system
from tests.test_ui import canvas  # noqa: F401


def waiting_app(drawing):
    app = App(input_system())
    app.step()
    app.workspace.select("Terminal")
    app.draw(*drawing)
    return app


def test_selected_receiver_is_pinned_while_typing_and_enter_sends_only_to_it(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    target = field.target
    assert target == 0
    app.handle_click(field.field.center)
    assert field.editing
    for key in (pygame.K_r, pygame.K_q, pygame.K_1, pygame.K_SPACE, pygame.K_p):
        assert app.handle_key(key)
    handle_event(app, pygame.event.Event(pygame.TEXTINPUT, text="rq1 p"))
    for _ in range(5):
        app.update()
        app.draw(*canvas)
    assert field.text == "rq1 p" and field.target == target
    assert app.system.cycle == 1 and not app.running
    app.handle_key(pygame.K_RETURN)
    assert bytes(app.system.console.input_buffers[target]) == b"rq1 p\n"
    assert field.target != target
    assert not field.text
    assert not app.running


def test_ctrl_d_does_not_close_input_and_enter_reset_escape_work(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    target = field.target
    app.handle_click(field.field.center)
    app.input_text("hi")
    app.handle_key(pygame.K_d, pygame.KMOD_CTRL)
    assert not app.system.console.input_closed_harts
    assert not app.system.console.input_buffers
    assert field.text == "hi"
    app.handle_key(pygame.K_RETURN)
    assert bytes(app.system.console.input_buffers[target]) == b"hi\n"
    assert app.terminal_panel.lines() == ["[Hart 0 / Cycle 1] > hi"]
    assert app.handle_key(pygame.K_ESCAPE)
    assert not field.editing
    app.reset()
    assert field.target is None and not field.text
    assert not app.system.console.input_closed_harts
    assert not app.system.console.waiting_for_input
    assert not app.terminal_panel.lines()


def test_editor_cursor_unicode_and_shortcuts(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    app.handle_click(field.field.center)
    app.input_text("中文")
    app.handle_key(pygame.K_LEFT)
    app.input_text("A")
    assert field.text == "中A文"
    app.handle_key(pygame.K_BACKSPACE)
    assert field.text == "中文"
    app.handle_key(pygame.K_a, pygame.KMOD_CTRL)
    app.input_text("new")
    assert field.text == "new"
    target = field.target
    app.handle_click(field.send.center)
    assert bytes(app.system.console.input_buffers[target]) == b"new\n"


def test_clicking_away_and_focus_loss_end_input_editing(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    app.handle_click(field.field.center)
    app.input_text("draft")
    app.handle_click(app.speed_control.rect.center)
    assert not field.editing and app.speed_control.editing
    app.handle_click(field.field.center)
    assert field.editing and not app.speed_control.editing
    assert handle_event(app, pygame.event.Event(pygame.WINDOWFOCUSLOST))
    assert not field.editing
    assert field.text == "draft"


@pytest.mark.parametrize("size", [(1280, 720), (400, 300), (100, 50)])
def test_terminal_draw_is_read_only_and_clipped(canvas, size):  # noqa: F811
    app = waiting_app(canvas)
    surface = pygame.Surface(size)
    before = (
        app.system.cycle,
        app.terminal_panel.input.target,
        dict(app.system.console.input_buffers),
    )
    app.terminal_panel.draw(surface, canvas[1], surface.get_rect())
    assert (
        app.system.cycle,
        app.terminal_panel.input.target,
        dict(app.system.console.input_buffers),
    ) == before


def choose_hart(app, drawing, hart):
    field = app.terminal_panel.input
    app.handle_click(field.selector.center)
    assert field.opened
    app.draw(*drawing)
    area = next(area for owner, area in field.option_rects() if owner == hart)
    app.handle_click(area.center)
    assert field.target == hart and field.editing and not field.opened


def test_dropdown_routes_to_chosen_hart_and_keeps_drafts(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    app.handle_click(field.field.center)
    app.input_text("zero draft")
    choose_hart(app, canvas, 2)
    assert not field.text
    app.input_text("two draft")
    choose_hart(app, canvas, 0)
    assert field.text == "zero draft"
    choose_hart(app, canvas, 2)
    assert field.text == "two draft"
    app.handle_key(pygame.K_RETURN)
    assert bytes(app.system.console.input_buffers[2]) == b"two draft\n"
    assert field.target == 0 and field.text == "zero draft"
    assert 0 not in app.system.console.input_buffers
    assert 2 not in [hart for hart, _ in field.option_rects()]


def test_dropdown_keyboard_and_enter_selection(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    app.handle_click(field.selector.center)
    app.handle_key(pygame.K_DOWN)
    app.handle_key(pygame.K_DOWN)
    assert app.handle_key(pygame.K_RETURN)
    assert field.target == 2 and not app.running
    app.input_text("two")
    app.handle_key(pygame.K_RETURN)
    assert bytes(app.system.console.input_buffers[2]) == b"two\n"
    assert not app.system.console.input_closed_harts
    app.handle_click(field.selector.center)
    assert app.handle_key(pygame.K_ESCAPE)
    assert not field.opened


def test_dropdown_refreshes_when_candidates_disappear_and_resets(canvas):  # noqa: F811
    app = waiting_app(canvas)
    field = app.terminal_panel.input
    app.handle_click(field.selector.center)
    for hart in (0, 1, 2):
        app.system.console.close_input(hart)
    app.update()
    assert field.target == 3 and not field.opened
    app.handle_click(field.selector.center)
    assert not field.opened  # Single waiting Hart needs no selection.
    app.reset()
    assert field.target is None and not field.drafts
    assert field.option_rects() == []


def test_dropdown_only_arrow_has_gray_fill(canvas):  # noqa: F811
    from src.ui.theme import BORDER, PANEL

    app = waiting_app(canvas)
    field = app.terminal_panel.input
    rect = field.selector
    surface = canvas[0]
    assert surface.get_at((rect.right - 3, rect.bottom - 3))[:3] == BORDER
    assert surface.get_at((rect.x + 50, rect.bottom - 3))[:3] == PANEL


def test_hart_selection_is_ui_local_and_only_reads_console_state(canvas):  # noqa: F811
    from src.ui.terminal_input import TerminalInput

    app = waiting_app(canvas)
    console = app.system.console
    first = app.terminal_panel.input
    second = TerminalInput(console)
    second.sync()
    states = console.waiting_for_input.copy()
    choose_hart(app, canvas, 2)
    assert first.target == 2 and second.target == 0
    assert console.waiting_for_input == states
    assert not console.input_buffers
    first.select_target(9)
    assert first.target == 2
    for _ in range(3):
        first.sync()
        second.sync()
    assert first.target == 2 and second.target == 0
    console.queue_input(2, b"answer\n")
    first.sync()
    assert first.target == 0 and first.candidates() == [0, 1, 3]


def test_input_has_no_description_row(canvas, monkeypatch):  # noqa: F811
    from src.ui import terminal_input
    from src.ui.terminal_input import INPUT_HEIGHT

    app = waiting_app(canvas)
    field = app.terminal_panel.input
    texts = []
    monkeypatch.setattr(terminal_input, "draw_text", lambda *args: texts.append(args[2]))
    rect = pygame.Rect(10, 10, 400, INPUT_HEIGHT)
    field.draw(*canvas, rect)
    assert "Enter" in texts
    assert not any("submit" in text or "unfocus" in text for text in texts)
    assert field.field.bottom == field.send.bottom == rect.bottom
