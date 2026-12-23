"""Launcher cache geometry inputs and calculated, read-only data capacity."""

import pygame
import pytest

from src.config import load_config
from src.ui.config_form import ConfigForm, save_yaml
from src.ui.launcher import Launcher
from src.ui.launcher_view import LauncherView
from src.ui.yaml_format import load_ui_yaml


@pytest.mark.parametrize(
    "capacity,line,ways,sets",
    [
        ("1KiB", "16B", "2", "32"),
        ("2^12", "64B", "0x04", "16"),
        ("4B", "4B", "1", "1"),
    ],
)
def test_loading_derives_sets_and_preserves_yaml_literals(capacity, line, ways, sets):
    form = ConfigForm()
    form.show(
        {"cache": {"capacity_bytes": capacity, "line_size_bytes": line, "associativity": ways}}
    )
    assert form.variables["cache", "num_sets"].get() == sets
    form.update_cache_capacity()
    values = form.field_literals()["cache"]
    assert values["capacity_bytes"] == capacity
    assert values["line_size_bytes"] == line
    assert values["associativity"] == ways
    assert "num_sets" not in values
    assert form.read().cache.num_sets == int(sets)


@pytest.mark.parametrize(
    "field,text,capacity",
    [
        ("num_sets", "64", 2048),
        ("associativity", "4", 2048),
        ("line_size_bytes", "32B", 2048),
    ],
)
def test_each_input_recomputes_capacity_and_round_trips(tmp_path, field, text, capacity):
    form = ConfigForm()
    form.variables["cache", field].set(text)
    form.update_cache_capacity()
    assert form.variables["cache", "capacity_bytes"].get() == "2KiB"
    config = form.read()
    assert config.cache.capacity_bytes == capacity
    path = tmp_path / "config.yaml"
    save_yaml(config, path, source=form.field_literals())
    assert "num_sets" not in load_ui_yaml(path)["cache"]
    restored = ConfigForm()
    restored.show(load_ui_yaml(path))
    assert restored.read().cache == load_config(path).cache == config.cache
    assert restored.variables["cache", "num_sets"].get() == str(config.cache.num_sets)


@pytest.mark.parametrize(
    "field,text",
    [
        ("num_sets", ""),
        ("num_sets", "0"),
        ("num_sets", "3"),
        ("associativity", "-2"),
        ("associativity", "three"),
        ("line_size_bytes", "2B"),
        ("line_size_bytes", "12B"),
    ],
)
def test_invalid_geometry_clears_capacity_and_blocks_use(field, text):
    form = ConfigForm()
    original = form.variables["cache", field].get()
    form.variables["cache", field].set(text)
    form.update_cache_capacity()
    assert form.variables["cache", "capacity_bytes"].get() == "--"
    with pytest.raises(ValueError, match="cache geometry"):
        form.read()
    form.variables["cache", field].set(original)
    form.update_cache_capacity()
    assert form.read().cache.capacity_bytes == 1024


def test_legacy_config_and_defaults_recalculate_sets():
    form = ConfigForm()
    form.show({"l1d": {"size": "2KiB", "line_size": "32B", "assoc": "4"}})
    assert form.variables["cache", "num_sets"].get() == "16"
    form.variables["cache", "num_sets"].set("128")
    form.show({})
    assert form.variables["cache", "num_sets"].get() == "32"
    assert form.read().cache.capacity_bytes == 1024


@pytest.mark.parametrize("size", [(820, 620), (1120, 860)])
def test_capacity_field_is_readonly_and_follows_geometry(tmp_path, monkeypatch, size):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    Launcher.open_display(size)
    try:
        app = Launcher(root=tmp_path)
        view = LauncherView(app)
        view.section = "cache"
        surface = pygame.display.get_surface()
        view.draw(surface)
        keys = [key for section, key in app.form.variables if section == "cache"]
        assert keys[:4] == ["num_sets", "associativity", "line_size_bytes", "capacity_bytes"]
        capacity = app.form.variables["cache", "capacity_bytes"]
        entry = view.ui.entries[capacity]
        assert entry.readonly and entry not in view.ui.visible
        before = capacity.get()
        entry.insert("999")
        entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0))
        monkeypatch.setattr(pygame.scrap, "get_text", lambda: "999")
        entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=pygame.KMOD_CTRL))
        assert capacity.get() == before
        app.form.variables["cache", "num_sets"].set("64")
        view.draw(surface)
        assert capacity.get() == "2KiB"
        # The calculated field never enters the keyboard-editing tab order.
        view.ui.select(view.ui.entries[app.form.variables["cache", "line_size_bytes"]])
        view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
        assert view.ui.focus.variable is app.form.variables["cache", "lookup_latency"]
    finally:
        pygame.quit()
