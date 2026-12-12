"""Observe all in-flight transfers, coherence reservations and current line states."""

from dataclasses import asdict, replace

import pygame
import pytest

from src.config import load_config
from src.core.cache import CacheState, MissStatus
from src.core.event import EventComponent, EventOperation
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE
from src.system import System
from src.ui.app import App
from src.ui.bus_panel import active_requests, line_states, request_lines
from src.ui.theme import WINDOW_SIZE, Fonts
from tests.program_paths import fixture_config
from tests.test_atomic_elf import CASE as CASE_PATH
from tests.test_system import EXIT, LOAD, STORE, make_system
from tests.test_system_cache import build
from tests.test_ui import snapshot

ELF_PATH = CASE_PATH / "main.elf"


def coherent_system(words, cores=2, protocol="MSI"):
    base = build(words, cores=cores)
    config = replace(base.config, system=replace(base.config.system, protocol=protocol))
    system = System(config, base._loader)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    return system


def seed_line(cache, address, state):
    tag, index, _ = cache.decode_address(address)
    line = cache.sets[index][0]
    line.tag, line.coherence_state = tag, state
    line.miss_state = MissStatus.UNCLASSIFIED
    return line


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("bus", [0, 2])
def test_concurrent_requests_stay_visible_through_dmem(cores, bus):
    system = make_system([LOAD, *EXIT], cores=cores, bus=bus)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE + 4 * hart.hart_id)
    assert active_requests(system) == []
    system.step()
    assert [task.hart_id for task in active_requests(system)] == list(range(cores))
    system.run(bus)
    requests = active_requests(system)
    assert len(requests) == cores
    assert all(task.events[-1].component is EventComponent.MEMORY for task in requests)
    assert all("MEMORY read" in request_lines(system, task)[0] for task in requests)
    system.run()
    assert active_requests(system) == []


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_coherence_wait_and_retry_are_not_an_eta(protocol):
    system = coherent_system([STORE, *EXIT], protocol=protocol)
    system.step()
    requests = active_requests(system)
    assert len(requests) == 2
    waiting = next(task for task in requests if task.events[-1].operation is EventOperation.WAIT)
    lines = request_lines(system, waiting)
    assert "WAIT coherence line" in lines[0]
    assert "request write" in lines[2]
    assert lines[4] == "Retry each cycle; finish unknown"
    system.step()
    assert "(1 cycles)" in request_lines(system, waiting)[3]
    assert system.bus.busy_lines == {DMEM_BASE}
    system.reset()
    assert active_requests(system) == [] and system.bus.busy_lines == set()


def test_shared_upgrade_is_visible_with_current_states():
    system = coherent_system([STORE, *EXIT])
    for cache in system.caches:
        seed_line(cache, DMEM_BASE, CacheState.SHARED)
    system.step()
    task = active_requests(system)[0]
    text = "\n".join(request_lines(system, task))
    assert "BusUpgr" in text and "H0:S" in text and "H1:S" in text


@pytest.mark.parametrize("protocol", ["MSI", "MESI"])
def test_snoop_writeback_stays_visible_while_waiting_for_dmem(protocol):
    system = coherent_system([LOAD, *EXIT], protocol=protocol)
    seed_line(system.caches[1], DMEM_BASE, CacheState.MODIFIED)
    system.run(3)
    task = next(task for task in active_requests(system) if task.hart_id == 0)
    lines = request_lines(system, task)
    assert "MEMORY write" in lines[0] and "via BusRd" in lines[2]
    assert "H1:M" in lines[-1]
    system.run(3)
    assert "H0:S" in line_states(system.bus, DMEM_BASE)
    assert "H1:S" in line_states(system.bus, DMEM_BASE)


@pytest.mark.parametrize("state", list(CacheState))
def test_current_states_do_not_change_miss_metadata(state):
    system = coherent_system(EXIT, protocol="MOESI")
    line = seed_line(system.caches[0], DMEM_BASE, state)
    before = asdict(line)
    assert line_states(system.bus, DMEM_BASE) == f"H0:{state.value}  H1:I"
    assert asdict(line) == before


def test_memory_lock_wait_is_distinct_from_coherence_wait():
    system = make_system([LOAD, *EXIT], bus=0)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.dmem._data[0].state.locked = True
    system.step()
    text = "\n".join(request_lines(system, active_requests(system)[0]))
    assert "WAIT DMEM range lock" in text and "coherence" not in text
    assert "finish unknown" in text
    system.reset()


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
@pytest.mark.parametrize("shared", [False, True])
def test_bus_rendering_is_read_only(monkeypatch, cores, shared):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    try:
        surface = pygame.display.set_mode(WINDOW_SIZE)
        system = coherent_system([STORE, *EXIT], cores=cores)
        # 不同 line 可並行；同一條 line 需等待 coherence 使用權。
        for hart in system.harts:
            if not shared:
                hart.write_reg(1, DMEM_BASE + hart.hart_id * 16)
        system.run(2)
        app = App(system)
        before = snapshot(system)
        caches = [[asdict(line) for ways in cache.sets for line in ways] for cache in system.caches]
        busy = set(system.bus.busy_lines)
        for _ in range(2):
            app.draw(surface, Fonts())
        assert snapshot(system) == before and system.bus.busy_lines == busy
        assert caches == [
            [asdict(line) for ways in cache.sets for line in ways] for cache in system.caches
        ]
        assert len(active_requests(system)) == cores
    finally:
        pygame.quit()


def test_atomic_bus_view_clears_on_reset():
    app = App(System(load_config(fixture_config(CASE_PATH)), ELFLoader(ELF_PATH)))
    app.system.run(80)
    expected = [request_lines(app.system, task) for task in active_requests(app.system)]
    assert len(expected) == 2
    app.reset()
    assert active_requests(app.system) == [] and app.system.bus.busy_lines == set()
