"""Shared assembly browsing and per-Hart PC colors do not advance the model."""

from types import SimpleNamespace

import pygame
import pytest

from src.core.elf import ELFImage, ELFSegment
from src.ui import imem_panel
from src.ui.app import App
from src.ui.imem_panel import ImemPanel
from src.ui.theme import HART_COLORS, LINE_HEIGHT, PADDING, draw_pc_background, hart_color
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_shared_pc_background_is_evenly_split(canvas, cores):  # noqa: F811
    surface, fonts = canvas
    app = App(make_system([NOP] * 100 + EXIT, cores=cores))
    app.workspace.select("IMEM")
    before = snapshot(app.system)
    app.draw(surface, fonts)
    area = app.workspace.layout.focused.content
    x, width = area.x + PADDING, area.w - 2 * PADDING
    # First row is a block heading; all Harts start at its first instruction.
    y = area.y + PADDING + 62 + LINE_HEIGHT
    for i in range(cores):
        left, right = x + width * i // cores, x + width * (i + 1) // cores
        assert surface.get_at(((left + right) // 2, y + LINE_HEIGHT - 1))[:3] == HART_COLORS[i]
    assert snapshot(app.system) == before


def test_pc_colors_move_with_each_hart(canvas):  # noqa: F811
    surface, fonts = canvas
    app = App(make_system([NOP] * 100 + EXIT, cores=4))
    app.workspace.select("IMEM")
    for index, hart in enumerate(app.system.harts):
        hart.pc = index * 4
    app.draw(surface, fonts)
    area = app.workspace.layout.focused.content
    for index in range(4):
        y = area.y + PADDING + 62 + (index + 1) * LINE_HEIGHT
        assert surface.get_at((area.right - PADDING - 1, y + LINE_HEIGHT - 1))[:3] == hart_color(
            index
        )


def test_partition_covers_every_pixel_in_hart_order(canvas):  # noqa: F811
    surface, _ = canvas
    rect = pygame.Rect(10, 10, 101, 18)
    draw_pc_background(surface, rect, [3, 0, 2, 2])
    for index, hart in enumerate([0, 2, 3]):
        left, right = rect.x + rect.w * index // 3, rect.x + rect.w * (index + 1) // 3
        for x in range(left, right):
            assert surface.get_at((x, rect.y))[:3] == hart_color(hart)


def test_imem_fixed_pages_manual_scroll_home_and_reset(canvas):  # noqa: F811
    app = App(make_system([NOP] * 200 + EXIT, cores=4))
    app.workspace.select("IMEM")
    app.draw(*canvas)
    panel = app.imem_panel
    app.handle_key(pygame.K_DOWN)
    assert panel.position.top == 1 and not panel.follow_pc
    app.system.harts[0].pc = 400
    app.draw(*canvas)
    assert panel.position.top == 1
    app.handle_key(pygame.K_RIGHT)
    assert panel.position.top == panel.rows and panel.position.row_offset == 0
    app.handle_key(pygame.K_LEFT)
    assert panel.position.top == 0
    panel.scroll(panel.rows)
    assert panel.position.page == 1 and panel.position.row_offset == 0
    app.selected = 3
    app.system.harts[3].pc = 600
    app.handle_key(pygame.K_HOME)
    app.draw(*canvas)
    assert panel.follow_pc
    assert panel.position.top <= panel.pc_row(600) < panel.position.top + panel.rows
    app.scroll(app.workspace.layout.focused.content.center, -1)
    assert not panel.follow_pc
    app.reset()
    assert panel.follow_pc and panel.position.top == 0
    app.change_mode("MSI")
    assert app.imem_panel.system is app.system
    assert app.imem_panel is not panel


def test_all_executable_blocks_symbols_and_unsupported_words(canvas):  # noqa: F811
    class Memory:
        def peek(self, address, size):
            assert size == 4
            return 0xFFFFFFFF if address == 0x1000 else NOP

    image = ELFImage(
        0,
        (
            ELFSegment(0x1000, 8, 5, b""),
            ELFSegment(0x80000000, 64, 6, b""),
            ELFSegment(0, 8, 5, b""),
        ),
        {"main": 0x1000},
    )
    system = SimpleNamespace(image=image, imem=Memory(), harts=[SimpleNamespace(hart_id=0, pc=0)])
    panel = ImemPanel(system)
    assert panel.count == 6
    assert panel.row(0) == (None, "Block 00000000 - 00000007")
    assert panel.row(1) == (0, "00000000  addi zero, zero, 0")
    assert panel.row(3) == (None, "Block 00001000 - 00001007")
    assert panel.row(4) == (0x1000, "00001000  .word 0xffffffff (unsupported)  <main>")
    assert panel.pc_row(0x1000) == 4
    assert panel.pc_row(0x80000000) is None
    assert panel.pc_row(1) is None
    panel.scroll(999)
    assert panel.position.top == 5
    panel.scroll(-999)
    assert panel.position.top == 0


@pytest.mark.parametrize("size", [(1280, 720), (800, 600), (260, 180)])
def test_imem_clipping_and_no_raw_machine_code(canvas, monkeypatch, size):  # noqa: F811
    _, fonts = canvas
    surface = pygame.Surface(size)
    app = App(make_system([NOP] * 100 + EXIT, cores=4))
    app.workspace.select("IMEM")
    calls = []
    monkeypatch.setattr(imem_panel, "draw_text", lambda *a, **kw: calls.append(a[2]))
    before = snapshot(app.system)
    app.draw(surface, fonts)
    assert surface.get_clip() == surface.get_rect()
    assert not any("00000013" in text for text in calls)
    if app.imem_panel.rows > 1:
        assert any("addi zero, zero, 0" in text for text in calls)
    assert snapshot(app.system) == before


def test_empty_imem_and_pc_outside_blocks(canvas, monkeypatch):  # noqa: F811
    app = App(make_system([NOP]))
    app.system.harts[0].pc = 0x80000000
    app.workspace.select("IMEM")
    app.draw(*canvas)
    app.handle_key(pygame.K_HOME)
    assert app.imem_panel.position.top == 0
    empty = SimpleNamespace(image=ELFImage(0, (), {}), harts=app.system.harts)
    panel = ImemPanel(empty)
    calls = []
    monkeypatch.setattr(imem_panel, "draw_text", lambda *a, **kw: calls.append(a[2]))
    surface, fonts = canvas
    panel.draw(surface, fonts, surface.get_rect())
    panel.scroll(1, by_page=True)
    panel.home(0)
    assert panel.position.top == 0 and "No executable ELF blocks" in calls
