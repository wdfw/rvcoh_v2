"""DMEM fills its cell and paginates by the current viewport capacity."""

import pygame
import pytest

from src.ui.goto_control import GOTO_HEIGHT
from src.ui.memory_panel import MemoryPanel
from src.ui.theme import LINE_HEIGHT, PADDING, Fonts
from tests.test_system import EXIT, make_system


@pytest.mark.parametrize(
    "width,height,columns,rows",
    [
        (760, 480, 2, 19),
        (1280, 720, 4, 32),
        (300, 300, 1, 9),
        (1600, 900, 5, 42),
        (100, 50, 1, 1),
    ],
)
def test_capacity_fills_viewport(width, height, columns, rows):
    panel = MemoryPanel(make_system(EXIT))
    panel.resize(pygame.Rect(0, 0, width, height))
    assert (panel.columns, panel.row_count) == (columns, rows)
    assert panel.words_per_page == columns * rows
    assert len(panel.rows()) == min(columns * rows, len(panel.system.dmem) // 4)


def test_resize_retains_previous_start_in_new_page_and_home_tracks_symbols():
    system = make_system(EXIT)
    base = system.dmem.end_address - len(system.dmem)
    system.image.symbols["counter"] = base + 512
    panel = MemoryPanel(system)
    panel.resize(pygame.Rect(0, 0, 300, 300))
    panel.home()
    assert any(name == "counter" for _, _, name in panel.rows())
    panel.change_page(2)
    address = panel.rows()[0][0]
    panel.resize(pygame.Rect(0, 0, 760, 480))
    assert address in [row[0] for row in panel.rows()]
    panel.home()
    assert any(name == "counter" for _, _, name in panel.rows())


def test_pages_cover_memory_without_gaps_and_resize_clamps_last_page():
    panel = MemoryPanel(make_system(EXIT))
    panel.resize(pygame.Rect(0, 0, 760, 480))
    addresses = []
    for page in range(panel.page_count):
        panel.page = page
        addresses.extend(address for address, _, _ in panel.rows())
    assert addresses == list(range(panel.base, panel.system.dmem.end_address, 4))
    panel.resize(pygame.Rect(0, 0, 1280, 720))
    assert panel.page < panel.page_count
    panel.change_page(panel.page_count)
    assert panel.page == panel.page_count - 1
    assert panel.rows()[-1][0] == panel.system.dmem.end_address - 4


def test_drawing_uses_last_available_row_and_all_columns(monkeypatch):
    from src.ui import memory_panel

    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.font.init()
    panel = MemoryPanel(make_system(EXIT))
    surface = pygame.Surface((760, 480))
    calls = []
    monkeypatch.setattr(panel, "_draw_word", lambda *args: calls.append((args[2], args[3])))
    try:
        panel.draw(surface, Fonts(), surface.get_rect())
        assert len(calls) == panel.words_per_page == 38
        assert len({x for x, _ in calls}) == panel.columns
        bottom = max(y for _, y in calls) + LINE_HEIGHT
        assert (
            0 <= surface.get_height() - PADDING - GOTO_HEIGHT - LINE_HEIGHT - bottom < LINE_HEIGHT
        )
        assert panel.page_count == (len(panel.system.dmem) + 151) // 152
        assert memory_panel.MIN_COLUMN_WIDTH == 280
    finally:
        pygame.quit()
