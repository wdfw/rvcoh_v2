"""Independent per-Hart code cells, focus, scrolling and lower-row resizing."""

from dataclasses import replace

import pygame
import pytest

from src.core.elf import SourceRange
from src.ui import source_panel
from src.ui.app import App
from src.ui.theme import DIM_TEXT, HIGHLIGHT, LINE_HEIGHT, PADDING, Fonts
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import snapshot


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.Surface((1280, 720)), Fonts()
    pygame.quit()


def code_app(cores=2):
    system = make_system([NOP, *EXIT], cores=cores)
    system.image = replace(
        system.image,
        source_ranges=(
            SourceRange(0, 4, "main.c", 30),
            SourceRange(4, 8, "main.c", 40),
            SourceRange(8, 12, "other.c", 2),
        ),
    )
    app = App(system)
    app.sources.files["main.c"] = [f"int line_{i};" for i in range(1, 101)]
    app.sources.files["other.c"] = ["int x;", "int y;", "int z;"]
    return app


def select_code(app, hart):
    app.select(hart)
    rect = app.workspace.code_cells(app.workspace.layout.focused)[1]
    app.handle_click(rect.center)
    app.workspace.mouse_up(rect.center)
    return rect


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("size", [(1280, 720), (800, 600), (480, 320), (260, 180)])
def test_three_cells_fit_and_code_is_bottom_right(canvas, cores, size):
    _, fonts = canvas
    app = code_app(cores)
    surface = pygame.Surface(size)
    before = snapshot(app.system)
    for hart in range(cores):
        app.select(hart)
        app.draw(surface, fonts)
        group = app.workspace.layout.focused
        cpu, cache, horizontal = app.workspace.cells(group)
        _, code, vertical = app.workspace.code_cells(group)
        assert cache.top == code.top and cpu.bottom == horizontal.top
        assert cache.right == vertical.left and code.left == vertical.right
        assert all(group.content.contains(rect) for rect in (cpu, cache, code))
        assert not cpu.colliderect(code) and not cache.colliderect(code)
    assert snapshot(app.system) == before


def test_code_focus_scroll_is_per_hart_and_home_follows_pc(canvas, monkeypatch):
    app = code_app()
    app.draw(*canvas)
    rect = select_code(app, 0)
    app.draw(*canvas)
    assert app.workspace.focused_cell == "code" and app.workspace.focus_rect() == rect
    assert canvas[0].get_at(rect.topleft)[:3] == HIGHLIGHT
    before = snapshot(app.system)
    panel = app.source_panels[0]
    app.handle_key(pygame.K_DOWN)
    first = panel.offset
    app.handle_key(pygame.K_DOWN)
    assert panel.offset == first + 1
    app.handle_key(pygame.K_UP)
    assert panel.offset == first and app.source_panels[1].offset is None
    app.handle_key(pygame.K_h)
    assert snapshot(app.system) == before
    app.system.harts[0].pc = 4
    app.draw(*canvas)
    assert panel.offset == first
    app.handle_key(pygame.K_HOME)
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *a, **kw: calls.append(a))
    app.draw(*canvas)
    assert panel.offset is None
    assert any(a[2].startswith(">") and "line_40" in a[2] for a in calls)


def test_code_scroll_bounds_file_change_and_reset(canvas):
    app = code_app()
    app.draw(*canvas)
    select_code(app, 0)
    panel = app.source_panels[0]
    panel.scroll(10000)
    assert panel.offset == 99
    panel.scroll(-10000)
    assert panel.offset == 0
    app.system.harts[0].pc = 8
    app.draw(*canvas)
    assert panel.path == "other.c" and panel.offset is None
    panel.scroll(1)
    app.reset()
    assert all(p.offset is None for p in app.source_panels)


def test_code_left_right_move_visible_page_only(canvas):
    app = code_app()
    app.draw(*canvas)
    select_code(app, 0)
    panel = app.source_panels[0]
    panel.scroll(0)
    first = panel.offset
    before = snapshot(app.system)
    app.handle_key(pygame.K_RIGHT)
    assert panel.offset == (first // panel.rows + 1) * panel.rows
    assert app.source_panels[1].offset is None
    app.handle_key(pygame.K_LEFT)
    assert panel.offset == first // panel.rows * panel.rows
    assert snapshot(app.system) == before


def test_lower_split_resizes_without_changing_cpu_or_cycle(canvas):
    app = code_app()
    app.draw(*canvas)
    group = app.workspace.layout.focused
    cpu = app.workspace.cells(group)[0].copy()
    cache, code, divider = app.workspace.code_cells(group)
    app.handle_click(divider.center)
    app.workspace.mouse_move((divider.centerx - 80, divider.centery))
    app.workspace.mouse_up((divider.centerx - 80, divider.centery))
    app.draw(*canvas)
    assert app.workspace.cells(group)[0] == cpu
    assert app.workspace.code_cells(group)[0].w < cache.w
    assert app.workspace.code_cells(group)[1].w > code.w
    assert app.system.cycle == 0


def test_code_missing_source_is_safe_and_keeps_other_panels_unchanged(canvas):
    app = App(make_system(EXIT))
    app.draw(*canvas)
    select_code(app, 0)
    before = snapshot(app.system)
    for key in (pygame.K_UP, pygame.K_DOWN, pygame.K_HOME):
        app.handle_key(key)
        app.draw(*canvas)
    assert snapshot(app.system) == before
    assert app.source_panels[0].offset is None


@pytest.mark.parametrize("assembly", [False, True])
@pytest.mark.parametrize("hart", [0, 1])
def test_code_follow_label_tracks_own_hart_scroll_and_home(canvas, monkeypatch, assembly, hart):
    app = code_app()
    panel = app.source_panels[hart]
    panel.show_assembly = assembly
    texts = []
    calls = []

    def record(*args, **kwargs):
        texts.append(args[2])
        calls.append(args)

    monkeypatch.setattr(source_panel, "draw_text", record)
    rect = pygame.Rect(0, 0, 600, 300)
    title = "Assembly" if assembly else "Code"
    before = snapshot(app.system)
    panel.draw(*canvas, rect)
    assert texts[:2] == [title, f"follow: H{hart}"]
    assert calls[0][3] == (PADDING, PADDING)
    assert calls[1][3] == (PADDING, PADDING + LINE_HEIGHT)
    assert calls[1][4] == DIM_TEXT
    panel.scroll(1)
    texts.clear()
    panel.draw(*canvas, rect)
    assert texts[:2] == [title, "follow: off"]
    panel.home()
    texts.clear()
    panel.draw(*canvas, rect)
    assert texts[:2] == [title, f"follow: H{hart}"]
    assert snapshot(app.system) == before
