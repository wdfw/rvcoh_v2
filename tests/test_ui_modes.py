"""Switch memory wiring only before execution or after an explicit UI reset."""

from dataclasses import asdict, replace

import pygame
import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System
from src.ui import mode_selector
from src.ui.app import App
from src.ui.mode_selector import MODES, ModeSelector, current_mode
from src.ui.theme import BORDER, WINDOW_SIZE, Fonts
from tests.program_paths import EXAMPLE_ROOT, MATMUL, fixture_config
from tests.test_system import EXIT, NOP, make_system

CONFIG_PATH = fixture_config(MATMUL)
ELF_PATH = MATMUL / "main.elf"


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode(WINDOW_SIZE), Fonts()
    pygame.quit()


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("mode", MODES)
def test_modes_rebuild_connections_and_preserve_other_config(canvas, cores, mode):
    config = load_config(CONFIG_PATH)
    config = replace(config, system=replace(config.system, num_cores=cores))
    app = App(System(config, ELFLoader(ELF_PATH)))
    app.change_mode(mode)
    system = app.system
    assert current_mode(system.config.system) == mode
    assert system.config.cache == config.cache and system.config.bus == config.bus
    assert system.config.instruction == config.instruction
    assert system.config.dmem == config.dmem and system.config.imem == config.imem
    assert config.system.protocol == "MSI" and config.system.use_cache
    assert system.cycle == 0 and len(system.harts) == cores and app.can_change_mode
    assert not system.events and not system.active_transactions
    assert app.memory_panel.system is system
    assert [panel.cache for panel in app.cache_panels] == system.caches
    if mode == "No cache":
        assert not system.caches and type(system.bus) is Bus
        assert all(h.memory_port is system.bus for h in system.harts)
    else:
        assert len(system.caches) == cores
        assert all(h.memory_port is c for h, c in zip(system.harts, system.caches, strict=True))
        assert type(system.bus) is (Bus if mode == "Cache" else SnoopBus)
        assert all(type(c) is (Cache if mode == "Cache" else CoherentCache) for c in system.caches)
    app.draw(*canvas)


def test_mouse_dropdown_selection_outside_close_and_locked_click(canvas):
    app = App(make_system([NOP, *EXIT]))
    menu = app.mode_selector
    app.handle_click(menu.button.center)
    assert menu.opened
    app.handle_click(menu.option_rect(MODES.index("MOESI")).center)
    assert current_mode(app.system.config.system) == "MOESI" and not menu.opened
    app.handle_click(menu.button.center)
    app.handle_click((1, 700))
    assert not menu.opened
    system = app.system
    app.step()
    app.handle_click(menu.button.center)
    app.handle_click(menu.option_rect(0).center)
    assert not menu.opened and app.system is system
    app.reset()
    app.handle_click(menu.button.center)
    assert menu.opened


def test_keyboard_selection_consumes_enter_and_escape_without_running():
    app = App(make_system([NOP, *EXIT]))
    app.handle_click(app.mode_selector.arrow_button.center)
    app.handle_key(pygame.K_DOWN)
    app.handle_key(pygame.K_RETURN)
    assert current_mode(app.system.config.system) == "Cache"
    assert app.system.cycle == 0 and not app.running and app.can_change_mode
    app.handle_click(app.mode_selector.arrow_button.center)
    assert app.handle_key(pygame.K_ESCAPE)
    assert not app.mode_selector.opened
    assert not app.handle_key(pygame.K_ESCAPE)


def test_p_does_not_open_or_toggle_mode_dropdown():
    app = App(make_system([NOP, *EXIT]))
    app.handle_key(pygame.K_p)
    assert not app.mode_selector.opened
    app.handle_click(app.mode_selector.arrow_button.center)
    app.handle_key(pygame.K_p)
    assert app.mode_selector.opened
    assert app.system.cycle == 0 and not app.running


@pytest.mark.parametrize("enabled", [True, False])
def test_arrow_block_stays_at_right_for_every_mode(canvas, monkeypatch, enabled):
    surface, fonts = canvas
    menu = ModeSelector()
    position = menu.arrow_button.copy()
    labels = []
    original = mode_selector.draw_text

    def record(*args, **kwargs):
        labels.append(args[2])
        original(*args, **kwargs)

    monkeypatch.setattr(mode_selector, "draw_text", record)
    for mode in MODES:
        menu.draw(surface, fonts, mode, enabled)
        assert menu.arrow_button == position
        assert position.right == menu.button.right - 2
        assert surface.get_at((position.x + 1, position.y + 1))[:3] == BORDER
    assert all("[P]" not in label for label in labels)
    menu.button.move_ip(80, 20)
    assert menu.arrow_button == position.move(80, 20)


def test_started_run_locks_even_before_first_cycle_until_explicit_reset():
    app = App(make_system([NOP, *EXIT]))
    app.speed = 0.1
    original = app.system
    app.toggle_run()
    app.update()
    assert app.system.cycle == 0 and not app.can_change_mode
    app.toggle_run()
    app.change_mode("MSI")
    assert app.system is original
    app.reset()
    app.change_mode("MSI")
    assert app.system is not original and app.can_change_mode


def test_step_locks_mode_until_reset():
    app = App(make_system([NOP, *EXIT]))
    app.step()
    assert app.system.cycle == 1 and not app.can_change_mode
    app.handle_key(pygame.K_p)
    assert not app.mode_selector.opened
    app.reset()
    assert app.can_change_mode


def test_error_at_cycle_zero_requires_reset():
    app = App(make_system([0xFFFFFFFF]))
    app.step()
    assert app.message and not app.can_change_mode
    original = app.system
    app.change_mode("MSI")
    assert app.system is original
    app.reset()
    assert app.can_change_mode


def test_mode_switch_after_reset_discards_previous_state():
    app = App(make_system([0x00700513, *EXIT]))
    app.change_mode("MSI")
    while not app.system.finished:
        app.step()
    assert not app.can_change_mode
    app.reset()
    app.change_mode("No cache")
    assert not app.system.finished and not app.system.events
    assert app.system.transactions == [None] * len(app.system.harts)
    assert app.previous_regs == [h.regs for h in app.system.harts]
    assert app.system.harts[0].regs[10] == 0
    assert app.memory_panel.system is app.system and not app.cache_panels
    assert app.can_change_mode


def test_open_menu_is_read_only_and_preserves_elf_source(canvas):
    app = App(
        System(
            load_config(CONFIG_PATH),
            ELFLoader(ELF_PATH),
        ),
        source_root=EXAMPLE_ROOT,
    )
    app.change_mode("MESI")
    before = asdict(app.system.config.system)
    app.handle_click(app.mode_selector.arrow_button.center)
    app.draw(*canvas)
    assert asdict(app.system.config.system) == before and app.system.cycle == 0
    source = app.system.image.source_at(app.system.image.symbols["main"])
    assert app.sources.read(source.path) is not None


def test_failure_status_uses_replacement_system():
    app = App(make_system(EXIT))
    app.change_mode("No cache")
    app.system.harts[0].exited = True
    app.system.harts[0].exit_code = 1
    assert app.system.failed


@pytest.mark.parametrize("mode", MODES)
def test_selected_mode_runs_like_a_fresh_system(mode):
    app = App(
        System(
            load_config(CONFIG_PATH),
            ELFLoader(ELF_PATH),
        )
    )
    app.change_mode(mode)
    baseline = System(app.system.config, app.system.loader)
    baseline.run()
    app.toggle_run()
    while not app.system.finished and not app.message:
        app.step()
    assert not app.message and not app.system.failed
    assert app.system.cycle == baseline.cycle
    assert [h.regs for h in app.system.harts] == [h.regs for h in baseline.harts]
    assert [asdict(line) for c in app.system.caches for s in c.sets for line in s] == [
        asdict(line) for c in baseline.caches for s in c.sets for line in s
    ]
    assert not app.can_change_mode
