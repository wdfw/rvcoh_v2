"""Panel shortcut hints have their own footer row, separate from content and input."""

import pygame
import pytest

from src.ui import bus_panel, cache_panel, imem_panel, memory_panel, source_panel, terminal_panel
from src.ui.app import App
from src.ui.goto_control import GOTO_HEIGHT
from src.ui.terminal_input import INPUT_HEIGHT
from src.ui.theme import LINE_HEIGHT, PADDING
from tests.test_system import EXIT, NOP
from tests.test_ui import canvas  # noqa: F401
from tests.test_ui_bus import coherent_system


@pytest.mark.parametrize(
    "kind", ["cache", "source", "assembly", "imem", "memory", "bus", "terminal"]
)
@pytest.mark.parametrize("size", [(400, 300), (800, 600)])
def test_actions_are_a_separate_footer_row(canvas, monkeypatch, kind, size):  # noqa: F811
    app = App(coherent_system([NOP] * 200 + EXIT))
    modules = dict(
        cache=cache_panel,
        source=source_panel,
        assembly=source_panel,
        imem=imem_panel,
        memory=memory_panel,
        bus=bus_panel,
        terminal=terminal_panel,
    )
    panels = dict(
        cache=app.cache_panels[0],
        source=app.source_panels[0],
        assembly=app.source_panels[0],
        imem=app.imem_panel,
        memory=app.memory_panel,
        bus=app.bus_panel,
        terminal=app.terminal_panel,
    )
    panel = panels[kind]
    rect = pygame.Rect(0, 0, *size)
    calls = []
    original = modules[kind].draw_text

    def record(*args, **kwargs):
        calls.append((args[2], args[3]))
        return original(*args, **kwargs)

    monkeypatch.setattr(modules[kind], "draw_text", record)
    if kind == "cache":
        panel.draw(*canvas, rect, None, False)
    else:
        if kind == "assembly":
            panel.show_assembly = True
        panel.draw(*canvas, rect)
    reserved = (
        GOTO_HEIGHT
        if kind in ("cache", "imem", "memory")
        else INPUT_HEIGHT
        if kind == "terminal"
        else 0
    )
    footer_y = rect.bottom - PADDING - reserved - LINE_HEIGHT
    actions = [(text, pos) for text, pos in calls if "[↑↓]" in text]
    assert len(actions) == 1
    assert actions[0][1] == (PADDING, footer_y)
    assert all(
        pos[1] == footer_y
        for text, pos in calls
        if any(key in text for key in ("[V]", "[T]", "[Home]", "[Shift+C]", "[End]"))
    )
    assert all(
        pos[1] + LINE_HEIGHT <= footer_y
        for text, pos in calls
        if (text, pos) not in actions and text
    )
    if reserved == GOTO_HEIGHT:
        assert panel.goto.field.top == footer_y + LINE_HEIGHT
    if kind == "memory":
        assert panel.row_count == (footer_y - (PADDING + 24 + 3 * LINE_HEIGHT)) // LINE_HEIGHT
