"""Explicit source/assembly switching and read-only PC-following disassembly."""

import pygame
import pytest

from src.ui import disassembly_panel
from src.ui.app import App
from src.ui.window import handle_event
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import snapshot
from tests.test_ui_code_cell import canvas, code_app, select_code  # noqa: F401


def switch(app, key):
    handle_event(app, pygame.event.Event(pygame.KEYDOWN, key=key, mod=pygame.KMOD_SHIFT))


def test_shift_switch_is_per_focused_code_cell(canvas):  # noqa: F811
    app = code_app()
    app.draw(*canvas)
    switch(app, pygame.K_c)
    assert not any(p.show_assembly for p in app.source_panels)
    select_code(app, 0)
    app.handle_key(pygame.K_c)
    switch(app, pygame.K_s)
    assert not app.source_panels[0].show_assembly
    switch(app, pygame.K_c)
    assert [p.show_assembly for p in app.source_panels] == [True, False]
    switch(app, pygame.K_s)
    assert app.source_panels[0].show_assembly
    switch(app, pygame.K_c)
    assert not app.source_panels[0].show_assembly
    switch(app, pygame.K_c)
    app.reset()
    assert not app.source_panels[0].show_assembly


@pytest.mark.parametrize("size", [(1280, 720), (800, 600), (260, 180)])
def test_disassembly_highlights_actual_pc_without_source(canvas, monkeypatch, size):  # noqa: F811
    _, fonts = canvas
    surface = pygame.Surface(size)
    app = App(make_system([NOP] * 100 + EXIT))
    app.system.harts[0].pc = 80
    app.draw(surface, fonts)
    select_code(app, 0)
    switch(app, pygame.K_c)
    before = snapshot(app.system)
    calls = []
    monkeypatch.setattr(disassembly_panel, "draw_text", lambda *a, **kw: calls.append(a[2]))
    app.draw(surface, fonts)
    panel = app.source_panels[0]
    if panel.rows:
        assert "> 00000050  addi zero, zero, 0" in calls
        assert not any("00000013" in text for text in calls)
    assert snapshot(app.system) == before


def test_assembly_scroll_pages_home_and_pc_follow(canvas):  # noqa: F811
    app = App(make_system([NOP] * 100 + EXIT))
    app.system.harts[0].pc = 80
    app.draw(*canvas)
    select_code(app, 0)
    switch(app, pygame.K_c)
    app.draw(*canvas)
    view = app.source_panels[0].disassembly
    top = view.position.top
    app.handle_key(pygame.K_DOWN)
    assert view.position.top == top + 1
    app.system.harts[0].pc = 120
    app.draw(*canvas)
    assert view.position.top == top + 1
    app.handle_key(pygame.K_RIGHT)
    assert view.position.row_offset == 0
    assert view.position.top == ((top + 1) // view.rows + 1) * view.rows
    app.handle_key(pygame.K_HOME)
    app.draw(*canvas)
    assert view.follow_pc and view.position.top <= 30 < view.position.top + view.rows
    app.handle_key(pygame.K_RIGHT)
    app.draw(*canvas)
    assert not view.follow_pc


def test_invalid_word_and_pc_outside_segment_are_safe(canvas, monkeypatch):  # noqa: F811
    app = App(make_system([0xFFFFFFFF, *EXIT]))
    app.draw(*canvas)
    select_code(app, 0)
    switch(app, pygame.K_c)
    view = app.source_panels[0].disassembly
    assert ".word 0xffffffff (unsupported)" in view.line(0)
    app.system.harts[0].pc = app.system.config.dmem.base_address
    calls = []
    monkeypatch.setattr(disassembly_panel, "draw_text", lambda *a, **kw: calls.append(a[2]))
    app.draw(*canvas)
    assert any("outside executable ELF segment" in text for text in calls)
    app.handle_key(pygame.K_DOWN)
    assert view.position.top == 0


def test_source_retention_survives_assembly_mode(canvas):  # noqa: F811
    app = code_app()
    app.draw(*canvas)
    select_code(app, 0)
    switch(app, pygame.K_c)
    app.system.harts[0].pc = 12
    app.draw(*canvas)
    panel = app.source_panels[0]
    assert panel.disassembly.hart.pc == 12 and panel.displayed_pc == 0
    switch(app, pygame.K_c)
    app.draw(*canvas)
    assert panel.path == "main.c" and panel.displayed_pc == 0
