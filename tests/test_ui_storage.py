"""Read-only cache and per-Hart memory panels, paging and cycle highlights."""

from dataclasses import asdict, replace

import pygame
import pytest

from src.cache.replacement_policy import LRUReplacementPolicy
from src.config import CacheConfig
from src.core.cache import CacheState, MissStatus
from src.memory.memory import DMEM_BASE
from src.system import System
from src.ui import cache_panel, memory_panel
from src.ui.app import App
from src.ui.cache_panel import CachePanel, line_state
from src.ui.memory_panel import MemoryPanel
from src.ui.theme import TEXT, WINDOW_SIZE, Fonts, memory_word
from tests.helpers import run_task
from tests.program_paths import fixture_config
from tests.test_system import EXIT, LOAD, NOP, STORE, make_system
from tests.test_ui import snapshot
from tests.test_ui_bus import coherent_system, seed_line


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode(WINDOW_SIZE), Fonts()
    pygame.quit()


def test_cache_heading_uses_byte_units(canvas, monkeypatch):
    surface, fonts = canvas
    cache = coherent_system(EXIT).caches[0]
    panel = CachePanel(cache, {})
    texts = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *a, **kw: texts.append(a[2]))
    panel.draw(surface, fonts, surface.get_rect(), None, False, False)
    config = cache.config
    assert texts[0] == (
        f"H0 L1 D$ {config.capacity_bytes} Byte / "
        f"{config.line_size_bytes} Byte / {config.associativity}-way"
    )


def storage_snapshot(system):
    lines = [[asdict(line) for ways in cache.sets for line in ways] for cache in system.caches]
    policies = []
    for cache in system.caches:
        policy = cache.replacement_policy
        if isinstance(policy, LRUReplacementPolicy):
            policies.append((policy._access_number, dict(policy._last_used)))
        else:
            policies.append(policy._random.getstate())
    memory = system.dmem.peek(
        system.dmem.end_address - len(system.dmem), len(system.dmem), read_byte=True
    )
    return snapshot(system), lines, policies, memory


@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("replacement", ["RANDOM", "LRU"])
def test_observation_does_not_change_execution(canvas, mode, replacement):
    surface, fonts = canvas
    base = coherent_system([STORE, LOAD, *EXIT])
    config = replace(
        base.config,
        system=replace(
            base.config.system,
            use_cache=mode != "DIRECT",
            protocol="NONE" if mode == "DIRECT" else mode,
            keeping_event=0,
        ),
        cache=replace(base.config.cache, replacement=replacement),
    )
    observed, baseline = [System(config, base._loader) for _ in range(2)]
    for system in (observed, baseline):
        for hart in system.harts:
            hart.write_reg(1, DMEM_BASE)
            hart.write_reg(2, 42)
    app = App(observed)
    for _ in range(50):
        before = storage_snapshot(observed)
        app.draw(surface, fonts)
        assert storage_snapshot(observed) == before
        if observed.finished:
            break
        app.step()
        baseline.step()
        assert storage_snapshot(observed) == storage_snapshot(baseline)
    assert observed.finished and baseline.finished


@pytest.mark.parametrize("line_size,assoc", [(4, 1), (16, 2), (64, 4)])
@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_geometry_all_core_counts_and_hex_decimal(canvas, line_size, assoc, cores):
    surface, fonts = canvas
    base = coherent_system([LOAD, *EXIT], cores=cores)
    config = replace(
        base.config,
        cache=CacheConfig(capacity_bytes=512, line_size_bytes=line_size, associativity=assoc),
    )
    system = System(config, base._loader)
    app = App(system)
    for cache in system.caches:
        run_task(cache.request_write(DMEM_BASE, 0x80000000, 4))
    for selected in range(cores):
        app.select(selected)
        for decimal in (False, True):
            app.hart_decimal[selected] = decimal
            app.memory_decimal = decimal
            before = storage_snapshot(system)
            app.draw(surface, fonts)
            assert storage_snapshot(system) == before
    panel = app.cache_panels[-1]
    rows = panel.visible_rows(app.workspace.cells(app.workspace.layout.focused)[1])
    app.handle_key(pygame.K_RIGHT)
    assert panel.offset == min(1, (len(panel.rows()) - 1) // rows) * rows
    app.handle_key(pygame.K_LEFT)
    assert panel.offset == 0


def test_memory_panel_reads_dmem_only_without_cache_mutation():
    system = coherent_system(EXIT)
    system.dmem.write(DMEM_BASE, bytes(range(32)), 32, write_byte=True)
    first = seed_line(system.caches[0], DMEM_BASE, CacheState.SHARED)
    first.data[:] = b"a" * 16
    second = seed_line(system.caches[0], DMEM_BASE + 16, CacheState.SHARED)
    second.data[:] = b"b" * 16
    peer = seed_line(system.caches[1], DMEM_BASE, CacheState.MODIFIED)
    peer.data[:] = b"c" * 16
    before = storage_snapshot(system)
    panel = MemoryPanel(system)
    panel.resize(pygame.Rect(0, 0, 960, 150))
    rows = panel.rows()
    assert rows[0] == (DMEM_BASE, 0x03020100, "")
    assert rows[4] == (DMEM_BASE + 16, 0x13121110, "")
    assert first.miss_state is MissStatus.UNCLASSIFIED
    assert storage_snapshot(system) == before


def test_private_caches_show_different_values_and_valid_dirty():
    base = coherent_system(EXIT)
    config = replace(base.config, system=replace(base.config.system, protocol="NONE"))
    system = System(config, base._loader)
    run_task(system.caches[0].request_write(DMEM_BASE, 7, 4))
    run_task(system.caches[1].request_write(DMEM_BASE, 9, 4))
    panel = MemoryPanel(system)
    assert panel.rows()[0] == (DMEM_BASE, 0, "")
    assert line_state(system.caches[0].sets[0][0]) == "VD"


def test_cache_filter_invalidation_scroll_and_snapshot(canvas, monkeypatch):
    surface, fonts = canvas
    system = coherent_system(EXIT)
    line = seed_line(system.caches[0], DMEM_BASE, CacheState.MODIFIED)
    line.data[:4] = (42).to_bytes(4, "little")
    panel = CachePanel(system.caches[0], {})
    panel.valid_only = True
    panel.remember()
    line.coherence_state = CacheState.INVALID
    assert len(panel.rows()) == 1 and panel.changed(0, 0, line)
    texts = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *args, **kwargs: texts.append(args[2]))
    rect = pygame.Rect(6, 400, 480, 200)
    panel.draw(surface, fonts, rect, None, False, True)
    assert "I!" in texts and "0000002a" in texts
    panel.remember()
    assert panel.rows() == []
    panel.valid_only = False
    panel.scroll(999, 2)
    assert panel.offset == len(panel.rows()) - 1
    panel.scroll(-999, 2)
    assert panel.offset == 0


def test_memory_paging_symbols_nondefault_base_and_keys():
    base = make_system([NOP, *EXIT])
    config = replace(
        base.config,
        dmem=replace(base.config.dmem, base_address=0x90000000, size=128, stack_size=16),
    )
    system = System(config, base._loader)
    system.image.symbols.update(counter=0x90000040, _end=0x90000050)
    app = App(system)
    panel = app.memory_panel
    panel.resize(pygame.Rect(0, 0, 960, 150))
    assert panel.page == 1 and panel.page_count == 3
    assert panel.rows()[0][2] == "counter"
    panel.change_page(1)
    assert panel.page == 2 and len(panel.rows()) == 8
    assert panel.rows()[-1][0] == 0x9000007C
    panel.change_page(100)
    assert panel.page == 2
    panel.change_page(-1)
    assert panel.page == 1
    panel.change_page(-100)
    assert panel.page == 0
    app.workspace.select("DMEM")
    app.handle_key(pygame.K_HOME)
    assert panel.page == 1


def test_memory_has_no_hart_view_and_shows_full_signed_values(canvas, monkeypatch):
    surface, fonts = canvas
    system = coherent_system(EXIT)
    system.dmem.write(DMEM_BASE, 0x80000000, 4)
    calls = []
    monkeypatch.setattr(memory_panel, "draw_text", lambda *args, **kwargs: calls.append(args))
    MemoryPanel(system).draw(surface, fonts, pygame.Rect(6, 400, 960, 280), True)
    assert any(call[2] == "-2147483648" and call[4] == TEXT for call in calls)
    assert not any("view" in call[2] or "Yellow" in call[2] for call in calls)
    assert memory_word(0xFFFFFFFF, True) == "-1"


def test_app_cache_controls_reset_and_own_scroll_positions():
    base = coherent_system(EXIT)
    config = replace(base.config, cache=CacheConfig(capacity_bytes=1024, line_size_bytes=64))
    app = App(System(config, base._loader))
    app.handle_key(pygame.K_PAGEDOWN)
    assert app.cache_panels[0].offset == 4 and app.cache_panels[1].offset == 0
    app.handle_key(pygame.K_t)
    assert app.cache_panels[0].show_address
    app.handle_key(pygame.K_v)
    assert all(panel.valid_only and panel.offset == 0 for panel in app.cache_panels)
    app.reset()
    assert all(panel.offset == 0 for panel in app.cache_panels)
    assert all(not panel.rows() for panel in app.cache_panels)


def test_long_line_starts_at_first_word_and_truncates(canvas, monkeypatch):
    surface, fonts = canvas
    base = coherent_system(EXIT)
    config = replace(base.config, cache=CacheConfig(capacity_bytes=1024, line_size_bytes=64))
    system = System(config, base._loader)
    line = seed_line(system.caches[0], DMEM_BASE, CacheState.EXCLUSIVE)
    line.data[:] = b"".join(value.to_bytes(4, "little") for value in range(16))
    panel = CachePanel(system.caches[0], {})
    calls = []
    monkeypatch.setattr(cache_panel, "draw_text", lambda *args, **kwargs: calls.append(args[2]))
    panel.draw(surface, fonts, pygame.Rect(6, 400, 480, 200), None, False, False)
    assert "00000000" in calls and "0000000f" not in calls
    assert "..." in calls
    assert not any("Left/Right" in text or "data+" in text for text in calls)


def test_reset_restores_cache_highlight_baseline():
    from src.config import load_config
    from src.memory.loader import ELFLoader
    from tests.test_atomic_elf import CASE as CASE_PATH

    app = App(System(load_config(fixture_config(CASE_PATH)), ELFLoader(CASE_PATH / "main.elf")))
    for _ in range(100):
        app.step()
    app.reset()
    assert all(not panel.changed(*row) for panel in app.cache_panels for row in panel.rows())
