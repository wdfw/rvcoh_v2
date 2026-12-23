"""Unreadable source locations retain each Hart's last readable code view."""

from dataclasses import replace

import pygame
import pytest

from src.core.elf import SourceRange
from src.ui import source_panel
from src.ui.theme import LINE_HEIGHT, PADDING
from tests.test_ui import snapshot
from tests.test_ui_code_cell import canvas, code_app, select_code  # noqa: F401


def unavailable_app(mode):
    app = code_app()
    ranges = () if mode == "gap" else (SourceRange(12, 20, "lib.c", 175),)
    image = replace(app.system.image, source_ranges=app.system.image.source_ranges + ranges)
    app.system.image = image
    for panel in app.source_panels:
        panel.image = image
    app.sources.files["lib.c"] = ["short file"] if mode == "outside" else None
    return app


@pytest.mark.parametrize("mode", ["missing", "outside", "gap"])
def test_keep_source_highlight_and_scroll_then_resume(canvas, monkeypatch, mode):  # noqa: F811
    app = unavailable_app(mode)
    app.draw(*canvas)
    select_code(app, 0)
    panel = app.source_panels[0]
    panel.scroll(1)
    offset = panel.offset
    app.system.harts[0].pc = 12
    before = snapshot(app.system)
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *a, **kw: calls.append(a[2]))
    app.draw(*canvas)
    assert panel.displayed_pc == 0 and panel.offset == offset
    assert "main.c:30" not in calls
    assert any(text.startswith(">") and "line_30" in text for text in calls)
    assert panel.source_error in calls and not any("last source" in text for text in calls)
    app.handle_key(pygame.K_DOWN)
    assert panel.offset == offset + 1
    app.handle_key(pygame.K_HOME)
    app.draw(*canvas)
    assert panel.offset is None and panel.displayed_pc == 0
    assert snapshot(app.system) == before
    app.system.harts[0].pc = 4
    app.draw(*canvas)
    assert panel.displayed_pc == 4
    app.system.harts[0].pc = 8
    app.draw(*canvas)
    assert panel.path == "other.c" and panel.displayed_pc == 8


def test_first_unavailable_location_and_reset_have_no_retained_source(canvas):  # noqa: F811
    app = unavailable_app("missing")
    panel = app.source_panels[0]
    app.system.harts[0].pc = 12
    app.draw(*canvas)
    assert panel.last_source_pc is None and panel.displayed_pc == 12
    app.system.harts[0].pc = 0
    app.draw(*canvas)
    assert panel.last_source_pc == 0
    app.reset()
    assert panel.last_source_pc is None
    app.system.harts[0].pc = 12
    app.draw(*canvas)
    assert panel.displayed_pc == 12


def test_steps_track_hidden_harts_without_rendering(monkeypatch):
    app = unavailable_app("missing")
    app.system.harts[1].pc = 4

    def enter_library():
        for hart in app.system.harts:
            hart.pc = 12

    monkeypatch.setattr(app.system, "step", enter_library)
    app.step()
    assert [panel.displayed_pc for panel in app.source_panels] == [0, 4]
    app.system.harts[0].pc = 8
    app.step()
    assert [panel.displayed_pc for panel in app.source_panels] == [8, 4]


def test_reset_returns_source_to_initial_location():
    app = code_app()
    while app.system.harts[0].pc == 0:
        app.step()
    assert app.source_panels[0].displayed_pc == 4
    app.reset()
    assert app.system.harts[0].pc == 0
    app.source_panels[0].remember_location()
    assert app.source_panels[0].displayed_pc == 0


@pytest.mark.parametrize(
    "mode,message",
    [
        ("missing", "lib.c:175 (source unavailable)"),
        ("outside", "lib.c:175 (line out of range)"),
        ("gap", "PC 0x0000000c (no source mapping)"),
    ],
)
def test_location_header_reports_current_failure(canvas, monkeypatch, mode, message):  # noqa: F811
    app = unavailable_app(mode)
    app.draw(*canvas)
    rect = select_code(app, 0)
    panel = app.source_panels[0]
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *a, **kw: calls.append(a))
    panel.draw(*canvas, rect)
    header_y = rect.top + PADDING + 2 * LINE_HEIGHT
    assert calls[2][2] == "main.c:30" and calls[2][3][1] == header_y
    assert panel.rows == (rect.height - 2 * PADDING - 4 * LINE_HEIGHT) // LINE_HEIGHT
    capacity = panel.rows
    app.system.harts[0].pc = 12
    calls.clear()
    panel.draw(*canvas, rect)
    assert calls[2][2] == message and calls[2][3][1] == header_y
    assert panel.rows == capacity and panel.displayed_pc == 0
    assert any(call[2].startswith(">") and "line_30" in call[2] for call in calls)
    assert calls[0][2] == "Code"
    assert calls[1][2] == "follow: H0"
    assert calls[-1][2].startswith("[Shift+C]")
    app.system.harts[0].pc = 4
    calls.clear()
    panel.draw(*canvas, rect)
    assert calls[2][2] == "main.c:40" and panel.displayed_pc == 4


def test_no_history_error_is_in_location_header(canvas, monkeypatch):  # noqa: F811
    app = unavailable_app("missing")
    app.system.harts[0].pc = 12
    app.draw(*canvas)
    rect = select_code(app, 0)
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *a, **kw: calls.append(a))
    app.source_panels[0].draw(*canvas, rect)
    assert len(calls) == 4
    assert calls[2][2] == "lib.c:175 (source unavailable)"
    assert calls[-1][2].startswith("[Shift+C]")
