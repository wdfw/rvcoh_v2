"""Original Hart colors and read-only miss/upgrade indicators for the new UI."""

from dataclasses import asdict, replace
from types import SimpleNamespace

import pygame
import pytest

from src.core.cache import CacheStatus
from src.core.event import Event
from src.core.event import EventComponent as C
from src.core.event import EventOperation as O
from src.memory.memory import DMEM_BASE
from src.system import System
from src.ui import cache_panel, hart_panel
from src.ui.app import App
from src.ui.cache_panel import CachePanel
from src.ui.hart_status import hart_status, status_color
from src.ui.theme import DIM_TEXT, HART_IDLE, HART_STAGE_COLORS, MISS_ROW, WINDOW_SIZE, Fonts, hart_color
from tests.test_system import EXIT, LOAD, STORE, make_system
from tests.test_ui_bus import coherent_system

HART_STATUS_COLORS = {
    "running": (120, 200, 120),
    "MISS": (240, 90, 90),
    "UPGRADE": (240, 150, 70),
    "EXITED": (140, 145, 160),
}


def task(*operations):
    events = []
    for component, operation, address in operations:
        event = Event(2, component=component, operation=operation, address=address)
        event.start(0)
        events.append(event)
    return SimpleNamespace(events=events)


@pytest.mark.parametrize("status", ["MISS", "UPGRADE", "EXITED"])
def test_wait_palette_matches_original(status):
    assert status_color(status) == HART_STATUS_COLORS[status]


def test_execution_stages_have_distinct_colors():
    stages = [stage.value.upper() for stage, _ in hart_panel.STAGES]
    assert set(HART_STAGE_COLORS) == set(stages)
    assert len({status_color(stage) for stage in stages}) == len(stages)
    assert status_color("IDLE") == HART_IDLE
    assert HART_IDLE not in HART_STAGE_COLORS.values()
    assert status_color("HIT") == HART_STATUS_COLORS["running"]


@pytest.mark.parametrize("stage,label", hart_panel.STAGES)
def test_heading_flow_and_summary_share_stage_color(monkeypatch, stage, label):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    surface = pygame.display.set_mode(WINDOW_SIZE)
    hart = make_system(EXIT).harts[0]
    hart.stage = stage
    calls = []
    original = hart_panel.draw_text

    def record(surface, font, text, position, color=(232, 232, 232), width=None):
        calls.append((text, color))
        original(surface, font, text, position, color, width)

    monkeypatch.setattr(hart_panel, "draw_text", record)
    try:
        fonts = Fonts()
        hart_panel.draw_hart(
            surface, fonts, pygame.Rect(0, 0, 1000, 400), hart, list(hart.regs), None, 0
        )
        expected = HART_STAGE_COLORS[stage.value.upper()]
        assert (stage.value.upper(), expected) in calls
        assert (label, expected) in calls
        assert ("HART 0", hart_color(0)) in calls
        for other, other_label in hart_panel.STAGES:
            if other is not stage:
                assert (other_label, DIM_TEXT) in calls
        calls.clear()
        hart_panel.draw_summary(
            surface,
            fonts,
            pygame.Rect(0, 400, 1000, 50),
            hart,
            SimpleNamespace(source_at=lambda pc: None),
        )
        assert (stage.value.upper(), expected) in calls
        assert hart.stage is stage
    finally:
        pygame.quit()


@pytest.mark.parametrize("status", list(CacheStatus))
def test_ui_reads_recorded_status_without_inspecting_cache(status):
    system = coherent_system(EXIT, cores=1)
    cache, hart = system.caches[0], system.harts[0]
    cache.status = status
    before = [[asdict(line) for line in ways] for ways in cache.sets]
    assert hart_status(hart) == hart.stage.value.upper()
    assert cache.status is status and not hasattr(hart, "status")
    assert [[asdict(line) for line in ways] for ways in cache.sets] == before


def test_direct_memory_has_no_miss_label():
    system = make_system([LOAD, *EXIT])
    system.harts[0].write_reg(1, DMEM_BASE)
    system.step()
    assert hart_status(system.harts[0]) == "MEMORY_ACCESS"
    system.run()
    assert hart_status(system.harts[0]) == "EXITED"


def test_dirty_eviction_marks_requested_set_not_writeback_address():
    system = coherent_system(EXIT, cores=1)
    cache = system.caches[0]
    request = task((C.CACHE, O.WRITE, DMEM_BASE), (C.MEMORY, O.WRITE, DMEM_BASE + 16))
    index, text = CachePanel(cache, {})._pending(request)
    assert index == cache.decode_address(DMEM_BASE)[1]
    assert f"0x{DMEM_BASE:08x}" in text


@pytest.mark.parametrize("bus_latency", [0, 2])
@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_memory_wait_does_not_infer_miss_status(bus_latency, protocol):
    base = coherent_system([LOAD, *EXIT], cores=1)
    config = replace(
        base.config,
        system=replace(base.config.system, protocol=protocol),
        bus=replace(base.config.bus, latency=bus_latency),
    )
    system = System(config, base.loader)
    hart = system.harts[0]
    hart.write_reg(1, DMEM_BASE)
    system.step()
    assert hart_status(hart) == "MEMORY_ACCESS"
    assert system.caches[0].status is CacheStatus.MISS
    system.run()
    assert hart_status(hart) == "EXITED"
    assert system.caches[0].status is CacheStatus.IDLE


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_miss_rendered_only_in_cache_panel(monkeypatch, cores):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    surface = pygame.display.set_mode(WINDOW_SIZE)
    app = App(coherent_system([STORE, *EXIT], cores=cores))
    app.step()
    assert all(cache.status is CacheStatus.MISS for cache in app.system.caches)
    calls = []
    original = hart_panel.draw_text

    def record(surface, font, text, position, color=(232, 232, 232), width=None):
        calls.append((text, color))
        original(surface, font, text, position, color, width)

    monkeypatch.setattr(hart_panel, "draw_text", record)
    monkeypatch.setattr(cache_panel, "draw_text", record)
    try:
        app.draw(surface, Fonts())
        assert not any(text == "MISS" for text, _ in calls)
        assert sum(text.startswith("MISS |") for text, _ in calls) == 1
        assert pygame.mask.from_threshold(surface, (*MISS_ROW, 255), (1, 1, 1, 1)).count() > 0
    finally:
        pygame.quit()
