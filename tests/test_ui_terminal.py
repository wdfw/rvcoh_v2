"""Timestamped guest stdout, reset and docked terminal rendering."""

import pygame
import pytest

from src.memory.loader import ELFLoader
from src.system import System
from src.ui import app as app_module
from src.ui.app import App
from src.ui.theme import Fonts
from tests.test_loader import make_elf
from tests.test_system import EXIT, make_system


def output_app(*, cores=1, latency=3):
    system = make_system([0x00000073, *EXIT], cores=cores, latencies={"ECALL": latency})
    address = system.config.dmem.base_address
    system.dmem.write(address, b"hello\ntail", 10, write_byte=True)
    for hart in system.harts:
        hart.write_reg(17, 64)
        hart.write_reg(10, 1)
        hart.write_reg(11, address)
        hart.write_reg(12, 10)
    return App(system)


def test_publication_cycle_is_not_end_of_step_cycle():
    app = output_app(cores=2, latency=0)
    app.step()
    assert app.system.cycle == 1
    assert app.system.console.output_lines == [(0, b"hello"), (1, b"hello")]
    assert "[Hart 0 / Cycle 0] hello" in app.terminal_panel.lines()
    assert "[Hart 0 / Cycle 0] tail" in app.terminal_panel.lines()
    app.system.console.take_output_lines()
    assert "[Hart 1 / Cycle 0] hello" in app.terminal_panel.lines()


def test_reset_clears_completed_and_partial_output():
    app = output_app()
    for _ in range(3):
        app.step()
    assert app.system.console.output_lines == [(0, b"hello")]
    assert "[Hart 0 / Cycle 3] hello" in app.terminal_panel.lines()
    app.reset()
    assert not app.terminal_panel.lines()
    assert app.system.console.current_cycle == 0


def test_run_after_reset_does_not_duplicate_output():
    app = output_app(latency=1)
    # Use an ELF data segment so reset restores the output bytes.
    words = [0x04000893, 0x00100513, 0x800005B7, 0x00600613, 0x00000073, *EXIT]
    code = b"".join(word.to_bytes(4, "little") for word in words)
    loader = ELFLoader(
        bytes(make_elf([(0, code, len(code), 5), (0x80000000, b"hello\n", 6, 6)], entry=0))
    )
    app = App(System(app.system.config, loader))
    for _ in range(5):
        app.step()
    expected = app.terminal_panel.lines()
    assert expected == ["[Hart 0 / Cycle 5] hello"]
    app.reset()
    assert not app.terminal_panel.lines()
    for _ in range(5):
        app.step()
    assert app.terminal_panel.lines() == expected


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.Surface((1280, 720)), Fonts()
    pygame.quit()


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_terminal_draw_scroll_and_header(canvas, cores, monkeypatch):
    surface, fonts = canvas
    app = output_app(cores=cores)
    group = app.workspace.layout.groups()[1]
    assert group.pages == ["BUS", "IMEM", "DMEM", "Terminal"]
    app.workspace.select("Terminal")
    console = app.system.console
    for cycle in range(50):
        console.current_cycle = cycle
        console.write_output(0, f"output {cycle}\n".encode())
    before = list(console.output_lines)
    app.draw(surface, fonts)
    app.handle_key(pygame.K_PAGEUP)
    assert app.terminal_panel.offset > 0
    app.handle_key(pygame.K_END)
    assert app.terminal_panel.offset == 0
    app.scroll(group.content.center, 1)
    assert app.terminal_panel.offset == 3
    app.draw(surface, fonts)
    assert console.output_lines == before
    observed = []
    monkeypatch.setattr(app_module, "draw_text", lambda s, f, text, *a, **kw: observed.append(text))
    for running, expected in ((False, "Paused"), (True, "Running")):
        app.running = running
        app._draw_header(surface, fonts, app.workspace.layout.header)
        assert expected in observed
    for hart in app.system.harts:
        hart.exited = True
    app._draw_header(surface, fonts, app.workspace.layout.header)
    assert "Finished" in observed


def test_terminal_labels_and_hart_colors(canvas, monkeypatch):
    from src.ui import terminal_input, terminal_panel
    from src.ui.theme import hart_color

    app = output_app(cores=4)
    console = app.system.console
    for hart in range(4):
        console.write_output(hart, b"Enter a number: ")
        console.submit_input_line(hart, str(hart + 10))
    console.waiting_for_input[3] = True
    console.input_buffers.clear()
    panel = app.terminal_panel
    panel.input.sync()
    panel.input.begin_edit()
    panel.input.input_text("draft")
    observed = []

    def capture(surface, font, text, position, color=None, *args, **kwargs):
        observed.append((text, color))

    monkeypatch.setattr(terminal_panel, "draw_text", capture)
    monkeypatch.setattr(terminal_input, "draw_text", capture)
    panel.draw(canvas[0], canvas[1], pygame.Rect(0, 0, 600, 600))
    labels = [text for text, _ in observed]
    assert "Terminal" in labels and "Enter" in labels
    assert not any("EOF" in text or "stdout" in text or "stdin" in text for text in labels)
    for hart in range(4):
        assert (f"[Hart {hart} / Cycle 0] Enter a number: ", hart_color(hart)) in observed
        assert (f"[Hart {hart} / Cycle 0] > {hart + 10}", hart_color(hart)) in observed
    assert ("draft", hart_color(3)) in observed
