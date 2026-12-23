"""Config-driven layout costs match the actual memory/cache event generators."""

import json
import os
import subprocess
import sys
from dataclasses import replace
from unittest.mock import Mock

import pygame
import pytest

from src.config import Config
from src.core.atomic import AtomicOperation
from src.system import System
from src.ui import launcher, system_layout_window
from src.ui.config_form import config_to_mapping
from src.ui.launcher_view import LauncherView
from src.ui.system_layout import data_flows
from src.ui.system_layout_view import SystemLayoutView
from tests.test_system import EXIT, make_system


def config_for(mode="MSI", cores=4):
    config = Config()
    return replace(
        config,
        system=replace(
            config.system,
            num_cores=cores,
            use_cache=mode != "No cache",
            protocol="NONE" if mode == "No cache" else mode,
        ),
        cache=replace(
            config.cache, capacity_bytes=16, associativity=1, lookup_latency=2, snoop_latency=3
        ),
        bus=replace(config.bus, request_latency=5, response_latency=7),
        dmem=replace(config.dmem, read_latency=11, write_latency=13),
    )


def system_for(mode="MSI", cores=4):
    return System(config_for(mode, cores), make_system(EXIT).loader)


def flows(config):
    return {flow.name: flow for flow in data_flows(config)}


def cycles(request):
    return sum(event.required_cycles for event in request)


@pytest.mark.parametrize("mode", ["NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("cores", [1, 4])
def test_cache_miss_hit_writeback_and_atomic_match_real_events(mode, cores):
    system = system_for(mode, cores)
    costs = flows(system.config)
    cache = system.caches[0]
    address = system.config.dmem.base_address
    assert cycles(cache.request_read(address, 4)) == costs["Miss from DMEM"].cycles
    assert cycles(cache.request_read(address, 4)) == costs["Read hit / writable write hit"].cycles
    cycles(cache.request_write(address, 42, 4))
    assert (
        cycles(cache.request_write(address, 43, 4)) == costs["Read hit / writable write hit"].cycles
    )
    assert cycles(cache.request_read(address + 16, 4)) == (
        costs["Miss from DMEM"].cycles + costs["Dirty victim write-back"].cycles
    )
    system.reset()
    assert cycles(cache.request_atomic(address, AtomicOperation.ADD, 1)) == (
        costs["Atomic read-modify-write"].cycles
    )


@pytest.mark.parametrize("mode", ["MSI", "MESI", "MOESI"])
def test_upgrade_and_dirty_cache_to_cache_read_write_match_real_events(mode):
    system = system_for(mode)
    costs = flows(system.config)
    first, second = system.caches[:2]
    address = system.config.dmem.base_address
    cycles(first.request_read(address, 4))
    cycles(second.request_read(address, 4))
    assert cycles(first.request_write(address, 42, 4)) == costs["Write permission upgrade"].cycles
    assert cycles(second.request_read(address, 4)) == costs["Cache-to-cache read"].cycles
    system.reset()
    cycles(first.request_write(address, 42, 4))
    assert cycles(second.request_write(address, 43, 4)) == costs["Cache-to-cache write miss"].cycles


def test_no_cache_costs_match_real_bus_events():
    system = system_for("No cache")
    costs = flows(system.config)
    address = system.config.dmem.base_address
    assert cycles(system.bus.request_read(address, 4)) == costs["Direct read / LR"].cycles
    assert cycles(system.bus.request_write(address, 42, 4)) == costs["Direct write / SC"].cycles
    assert cycles(system.bus.request_atomic(address, AtomicOperation.ADD, 1)) == (
        costs["Atomic read-modify-write"].cycles
    )
    assert not any(
        "lookup" in dict(flow.stages) or "snoop" in dict(flow.stages) for flow in costs.values()
    )


def test_single_hart_has_no_peer_snoop_but_atomic_snoops_itself():
    costs = flows(config_for(cores=1))
    assert dict(costs["Miss from DMEM"].stages)["snoop"] == 0
    assert dict(costs["Atomic read-modify-write"].stages)["snoop all"] == 3
    assert not any("Cache-to-cache" in name for name in costs)


def test_zero_latencies_remain_visible_and_execute_is_not_double_counted():
    c = Config()
    c = replace(
        c,
        cache=replace(c.cache, lookup_latency=0, snoop_latency=0),
        bus=replace(c.bus, request_latency=0, response_latency=0),
        dmem=replace(c.dmem, read_latency=0, write_latency=0),
    )
    assert all(flow.cycles == 0 for flow in data_flows(c))
    assert dict(flows(c)["Miss from DMEM"].stages)["response"] == 0


@pytest.fixture
def display(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    launcher.Launcher.open_display()
    yield
    pygame.quit()


@pytest.mark.parametrize("mode", ["No cache", "NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_render_scroll_resize_preserves_config(display, mode, cores):
    config = config_for(mode, cores)
    before = config_to_mapping(config)
    view = SystemLayoutView(config)
    for size in ((1200, 900), (820, 600)):
        surface = pygame.Surface(size)
        view.draw(surface)
        assert view.max_scroll > 0
        view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_END), size[1])
        view.draw(surface)
        assert view.scroll == view.max_scroll
        view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_HOME), size[1])
        assert view.scroll == 0
    assert config_to_mapping(config) == before
    assert not view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE), 900)


@pytest.mark.parametrize("cores", [1, 2, 3, 4])
def test_architecture_nodes_and_edge_costs_replace_flow_cards(display, cores, monkeypatch):
    config = config_for(cores=cores)
    view = SystemLayoutView(config)
    texts = []
    original = view.ui.text

    def record(text, *args, **kwargs):
        texts.append(text)
        original(text, *args, **kwargs)

    monkeypatch.setattr(view.ui, "text", record)
    surface = view.render(1100)
    assert len(view.nodes) == 3 + 2 * cores
    assert all(surface.get_rect().contains(rect) for rect in view.nodes.values())
    rectangles = list(view.nodes.values())
    assert all(not a.colliderect(b) for i, a in enumerate(rectangles) for b in rectangles[i + 1 :])
    labels = [text for text, _ in view.edge_labels]
    assert labels.count("request: 5c") == cores
    assert labels.count("response: 7c") == cores
    assert labels.count("fetch: 0c") == cores
    assert ("parallel snoop: 3c" in labels) == (cores > 1)
    assert "Lookup: 2c  |  Snoop: 3c" in texts
    assert "Read: 11c  |  Write: 13c" in texts
    assert "Execute: 1c" in texts
    assert "Data flow / cycles" not in texts
    assert "Cache-to-cache read" not in texts
    assert all(surface.get_rect().contains(rect) for _, rect in view.edge_labels)
    assert view.nodes["hart0"].width < surface.get_width() // 2


def test_no_cache_diagram_has_direct_hart_bus_edges(display):
    view = SystemLayoutView(config_for("No cache", 2))
    view.render(1100)
    assert not any(name.startswith("cache") for name in view.nodes)
    assert not any("snoop" in text for text, _ in view.edge_labels)
    assert sum(text == "request: 5c" for text, _ in view.edge_labels) == 2


def test_show_layout_uses_unsaved_fields_without_build_or_config_file(
    display, tmp_path, monkeypatch
):
    app = launcher.Launcher(tmp_path)
    app.form.variables["system", "num_cores"].set("4")
    app.form.variables["bus", "request_latency"].set("17")
    app.form.variables["cache", "num_sets"].set("64")
    original_settings = app.settings_path.read_bytes()
    job = Mock()
    job.poll.return_value = False
    factory = Mock(return_value=job)
    monkeypatch.setattr(launcher, "LayoutWindow", factory)
    app.show_layout()
    config = factory.call_args.args[0]
    assert config.system.num_cores == 4 and config.bus.request_latency == 17
    assert config.cache.num_sets == 64
    assert app.settings_path.read_bytes() == original_settings
    assert app.variables["program"].get() == app.variables["config"].get() == ""
    app._poll()
    assert app.layout_window is job and not app.busy
    app.show_layout()
    job.cancel.assert_called_once()
    app.close()
    assert app.closed and app.layout_window is None


def test_invalid_config_does_not_open_or_replace_preview(display, tmp_path, monkeypatch):
    app = launcher.Launcher(tmp_path)
    job = Mock()
    app.layout_window = job
    app.form.variables["bus", "request_latency"].set("-1")
    factory = Mock()
    monkeypatch.setattr(launcher, "LayoutWindow", factory)
    app.show_layout()
    factory.assert_not_called()
    job.cancel.assert_not_called()
    assert app.message[0] == "System layout failed"


@pytest.mark.parametrize("blocked", ["busy", "dialog"])
def test_preview_respects_launcher_busy_state(display, tmp_path, monkeypatch, blocked):
    app = launcher.Launcher(tmp_path)
    setattr(app, blocked, True)
    factory = Mock()
    monkeypatch.setattr(launcher, "LayoutWindow", factory)
    app.show_layout()
    factory.assert_not_called()


def test_preview_close_and_failure_do_not_close_launcher(display, tmp_path):
    app = launcher.Launcher(tmp_path)
    app.layout_window = Mock(poll=Mock(return_value=True))
    app._poll()
    assert app.layout_window is None and not app.closed
    job = Mock(poll=Mock(side_effect=RuntimeError("preview error")))
    app.layout_window = job
    app._poll()
    job.cancel.assert_called_once()
    assert app.layout_window is None and not app.closed
    assert app.message == ("System layout failed", "preview error")


def test_worker_failure_releases_output_file(monkeypatch):
    def spawn(command, **options):
        options["stdout"].write(b"display initialization failed")
        return Mock(poll=Mock(return_value=1), returncode=1)

    monkeypatch.setattr(system_layout_window.subprocess, "Popen", spawn)
    window = system_layout_window.LayoutWindow(Config())
    with pytest.raises(RuntimeError, match="display initialization failed"):
        window.poll()
    assert window.output.closed


@pytest.mark.parametrize("size", [(820, 620), (1120, 860)])
def test_button_fits_generator_and_opens_preview(display, tmp_path, monkeypatch, size):
    app = launcher.Launcher(tmp_path)
    app.show_layout = Mock()
    view = LauncherView(app)
    view.draw(pygame.Surface(size))
    assert view.generator_rect.contains(view.show_layout_rect)
    assert view.show_layout_rect.bottom < view.section_tabs["system"].top
    view.handle(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=view.show_layout_rect.center)
    )
    app.show_layout.assert_called_once()


def test_worker_receives_config_snapshot_and_cleans_up(monkeypatch):
    process = Mock()
    process.poll.return_value = None
    request = {}

    def spawn(command, **options):
        request.update(json.loads(options["stdin"].read().decode("utf-8")))
        assert command[-1] == "src.ui.system_layout_window"
        assert options["cwd"].joinpath("src/ui/system_layout_window.py").is_file()
        return process

    monkeypatch.setattr(system_layout_window.subprocess, "Popen", spawn)
    window = system_layout_window.LayoutWindow(config_for(), parent_bounds=(1, 2, 1200, 900))
    assert request["config"] == config_to_mapping(config_for())
    assert request["parent_bounds"] == [1, 2, 1200, 900]
    assert not window.poll()
    window.cancel()
    process.terminate.assert_called_once()
    assert window.output.closed


def test_preview_real_process_draws_and_exits():
    script = """
import pygame
from src.ui.system_layout_view import SystemLayoutView
from src.ui.system_layout_window import main
original = SystemLayoutView.draw
def draw(self, surface):
    original(self, surface)
    pygame.event.post(pygame.event.Event(pygame.QUIT))
SystemLayoutView.draw = draw
main()
print('preview closed')
"""
    result = subprocess.run(
        [sys.executable, "-B", "-c", script],
        input=json.dumps({"config": config_to_mapping(config_for())}),
        text=True,
        capture_output=True,
        timeout=15,
        env={**os.environ, "SDL_VIDEODRIVER": "dummy"},
    )
    assert result.returncode == 0, result.stderr
    assert "preview closed" in result.stdout
