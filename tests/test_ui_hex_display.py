"""Registers, cache and DMEM always display hexadecimal values."""

import pygame
import pytest

from src.ui import cache_panel, hart_panel, memory_panel
from src.ui.app import KEY_HELP, App
from src.ui.theme import Fonts, format_word
from tests.helpers import run_task
from tests.test_system import EXIT, make_system
from tests.test_ui import snapshot


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode((1280, 720)), Fonts()
    pygame.quit()


@pytest.mark.parametrize(
    "value,expected",
    [(0, "00000000"), (42, "0000002a"), (0x80000000, "80000000"), (0xFFFFFFFF, "ffffffff")],
)
def test_word_format_is_always_hex(value, expected):
    assert format_word(value) == expected


@pytest.mark.parametrize("page", [0, 1, "DMEM", "IMEM", "BUS", "Terminal"])
def test_h_key_does_not_change_display_or_execution(canvas, page):
    app = App(make_system(EXIT, cores=2))
    app.workspace.select(page)
    if isinstance(page, int):
        app.workspace.focused_cell = "hart"
    app.draw(*canvas)
    before_image = pygame.image.tobytes(canvas[0], "RGB")
    before_state = snapshot(app.system)
    app.handle_key(pygame.K_h)
    app.draw(*canvas)
    assert pygame.image.tobytes(canvas[0], "RGB") == before_image
    assert snapshot(app.system) == before_state
    assert not hasattr(app, "hart_decimal")
    assert not hasattr(app, "memory_decimal")
    assert "[H]" not in KEY_HELP and "hex/dec" not in KEY_HELP


def test_register_cache_and_memory_values_remain_hex(canvas, monkeypatch):
    app = App(make_system(EXIT))
    app.change_mode("MSI")
    hart = app.system.harts[0]
    hart.write_reg(5, 0x80000000)
    address = app.memory_panel.base
    app.system.dmem.write(address, 0xFFFFFFFF, 4)
    cache = app.system.caches[0]
    run_task(cache.request_write(address, 42, 4))
    calls = {"hart": [], "cache": [], "memory": []}
    for name, module in [("hart", hart_panel), ("cache", cache_panel), ("memory", memory_panel)]:
        monkeypatch.setattr(
            module, "draw_text", lambda *args, _name=name, **kwargs: calls[_name].append(args[2])
        )
    app.draw(*canvas)
    app.cache_panels[0].draw(canvas[0], canvas[1], pygame.Rect(0, 0, 1000, 500), None, False)
    app.workspace.select("DMEM")
    app.draw(*canvas)
    assert any("t0 80000000" in text for text in calls["hart"])
    assert "0000002a" in calls["cache"]
    assert "ffffffff" in calls["memory"]
    assert f"{address:08x}" in calls["memory"]


def test_reset_and_mode_switch_need_no_format_state(canvas):
    app = App(make_system(EXIT))
    app.step()
    app.reset()
    for mode in ("MSI", "No cache"):
        app.change_mode(mode)
        app.draw(*canvas)
        assert not hasattr(app, "hart_decimal")
        assert not hasattr(app, "memory_decimal")
