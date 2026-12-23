"""Main-window controls and read-only rendering."""

from dataclasses import asdict

import pygame
import pytest

from src.config import Config, load_config
from src.core.event import EventComponent
from src.core.instruction import Instruction
from src.memory.loader import ELFLoader
from src.system import System
from src.ui.app import App, run_window
from src.ui.hart_panel import displayed_instruction, instruction_text
from src.ui.speed_control import MAX_SPEED, MIN_SPEED
from src.ui.theme import WINDOW_SIZE, Fonts, format_word
from tests.program_paths import fixture_config
from tests.test_atomic_elf import CASE as CASE_PATH
from tests.test_loader import make_elf
from tests.test_system import EXIT, NOP, make_system

ELF_PATH = CASE_PATH / "main.elf"


@pytest.fixture(autouse=True)
def timer(monkeypatch):
    now = [1000]
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: now[0])
    return now


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    surface = pygame.display.set_mode(WINDOW_SIZE)
    yield surface, Fonts()
    pygame.quit()


def test_controls_step_run_pause_finish_reset_and_speed(timer):
    app = App(make_system([NOP, *EXIT]))
    app.handle_key(pygame.K_SPACE)
    assert app.system.cycle == 1 and not app.running
    app.handle_key(pygame.K_RETURN)
    timer[0] += 1000
    app.update()
    assert app.system.cycle == 2 and app.running
    app.handle_key(pygame.K_RETURN)
    app.update()
    assert app.system.cycle == 2 and not app.running
    app.speed = MAX_SPEED
    app.toggle_run()
    timer[0] += 1000
    app.update()
    assert app.system.finished and not app.running and app.system.cycle == 4
    app.toggle_run()
    assert not app.running
    app.handle_key(pygame.K_r)
    assert app.system.cycle == 0 and not app.system.finished
    app.change_speed(1000)
    assert app.speed == MAX_SPEED
    app.change_speed(-1000)
    assert app.speed == MIN_SPEED
    assert not app.handle_key(pygame.K_ESCAPE)


def test_fractional_speed_and_register_highlight_snapshot(timer):
    app = App(make_system([0x00700513, *EXIT]))  # addi a0, zero, 7
    app.speed = 0.1
    app.toggle_run()
    for _ in range(9):
        timer[0] += 1000
        app.update()
    assert app.system.cycle == 0
    timer[0] += 1000
    app.update()
    assert app.system.cycle == 1
    assert app.previous_regs[0][10] == 0 and app.system.harts[0].regs[10] == 7


@pytest.mark.parametrize(
    "words,limit,error", [([0xFFFFFFFF], None, "ValueError"), ([NOP, *EXIT], 1, "TimeoutError")]
)
def test_errors_pause_and_reset_clears_message(words, limit, error, timer):
    app = App(make_system(words, limit=limit))
    app.toggle_run()
    timer[0] += 1000
    app.update()
    assert error in app.message and not app.running
    cycle = app.system.cycle
    app.step()
    assert app.system.cycle == cycle
    app.reset()
    assert app.message == "" and app.system.cycle == 0


@pytest.mark.parametrize("running", [False, True])
def test_b_key_does_not_change_simulation(running):
    code = b"".join(word.to_bytes(4, "little") for word in [NOP, *EXIT])
    loader = ELFLoader(bytes(make_elf([(0, code, len(code), 5)], entry=0)))
    app = App(System(Config(), loader))
    app.step()
    if running:
        app.toggle_run()
    expected = snapshot(app.system)
    assert app.handle_key(pygame.K_b)
    assert snapshot(app.system) == expected
    assert app.running == running


@pytest.mark.parametrize("count", [1, 2, 3, 4])
def test_layout_selection_and_rendering_are_read_only(canvas, count):
    surface, fonts = canvas
    app = App(make_system([NOP, *EXIT], cores=count, latencies={"ADDI": 3}))
    for selected in range(count):
        app.select(selected)
        layout = app.workspace.layout
        rects = [layout.header, *(group.rect for group in layout.visible_groups())]
        assert all(surface.get_rect().contains(r) for r in rects)
        assert all(not a.colliderect(b) for i, a in enumerate(rects) for b in rects[i + 1 :])
        assert sum(isinstance(group.active, int) for group in layout.visible_groups()) == 1
        before = snapshot(app.system)
        app.draw(surface, fonts)
        assert snapshot(app.system) == before
    app.step()
    group = app.workspace.layout.focused
    app.handle_click(app.workspace.cells(group)[0].center)
    app.handle_key(pygame.K_h)
    before = snapshot(app.system)
    app.draw(surface, fonts)
    assert snapshot(app.system) == before
    app.handle_key(pygame.K_TAB)
    assert app.selected == count - 1
    app.handle_key(pygame.K_1)
    assert app.selected == 0
    app.handle_key(pygame.K_4)
    assert app.selected == (3 if count == 4 else 0)


def test_actual_atomic_case_runs_and_draws_without_changes(canvas, timer):
    surface, fonts = canvas
    system = System(load_config(fixture_config(CASE_PATH)), ELFLoader(ELF_PATH))
    app = App(system)
    while not any(
        t.events[-1].component is EventComponent.MEMORY for t in system.active_transactions
    ):
        app.step()
    before = snapshot(system)
    lines = [[asdict(line) for line in ways] for cache in system.caches for ways in cache.sets]
    app.draw(surface, fonts)
    assert snapshot(system) == before
    assert lines == [
        [asdict(line) for line in ways] for cache in system.caches for ways in cache.sets
    ]
    app.speed = MAX_SPEED
    app.toggle_run()
    while app.running:
        timer[0] += 34
        app.update()
    # AMOs now pay read + write, changing both total time and the racy counter order.
    assert not app.message and system.finished and system.cycle == 11390
    assert system.console.output_lines == [(0, b"Atomic: 200"), (0, b"Normal: 103")]
    app.draw(surface, fonts)
    app.reset()
    assert system.console.output_lines == [] and system.active_transactions == []
    assert not system.bus.busy_lines


def test_window_closes_and_releases_pygame(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setattr(pygame.event, "get", lambda: [pygame.event.Event(pygame.QUIT)])
    run_window(App(make_system(EXIT)), "test")
    assert not pygame.display.get_init()


@pytest.mark.parametrize(
    "instruction,text",
    [
        (Instruction(0, "ADDI", rd=10, rs1=0, imm=-1), "addi a0, zero, -1"),
        (Instruction(0, "LW", rd=10, rs1=2, imm=4), "lw a0, 4(sp)"),
        (Instruction(0, "SW", rs1=2, rs2=10, imm=8), "sw a0, 8(sp)"),
        (Instruction(0, "BEQ", rs1=10, rs2=11, imm=12), "beq a0, a1, 12"),
        (Instruction(0, "LUI", rd=10, imm=0x80000000), "lui a0, 0x80000000"),
        (Instruction(0, "JAL", rd=1, imm=12), "jal ra, 12"),
        (Instruction(0, "ECALL"), "ecall"),
        (Instruction(0, "LR.W", rd=10, rs1=11, aq=True), "lr.w.aq a0, (a1)"),
        (Instruction(0, "SC.W", rd=10, rs1=11, rs2=12, rl=True), "sc.w.rl a0, a2, (a1)"),
        (
            Instruction(0, "AMOADD.W", rd=10, rs1=11, rs2=12, aq=True, rl=True),
            "amoadd.w.aqrl a0, a2, (a1)",
        ),
    ],
)
def test_instruction_format(instruction, text):
    assert instruction_text(instruction) == text


def test_instruction_labels_and_numeric_format():
    system = make_system(EXIT, latencies={"ADDI": 2})
    hart = system.harts[0]
    assert displayed_instruction(hart, None).startswith("next:")
    system.step()
    assert displayed_instruction(hart, system.active_transactions[0]).startswith("current:")
    system.run()
    assert displayed_instruction(hart, None) == "last: ecall"
    assert format_word(0xFFFFFFFF) == "ffffffff"
    assert format_word(42) == "0000002a"
    assert format_word(0x80000000) == "80000000"


def snapshot(system):
    return (
        system.cycle,
        [(h.pc, tuple(h.regs), h.stage, h.exit_code) for h in system.harts],
        [cache.status for cache in system.caches],
        [(hart, asdict(event)) for hart, event in system.events],
        [(t.hart_id, [asdict(event) for event in t.events]) for t in system.active_transactions],
    )
