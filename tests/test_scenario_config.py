"""Scenario L1 geometry can be shared with the original emulator."""

from dataclasses import fields, replace

import pytest
import yaml

from src.config import CacheConfig, Config, load_config
from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from tests.program_paths import MATMUL, fixture_config

CONFIG_PATH = fixture_config(MATMUL)


def test_matmul_explicitly_lists_all_config_fields():
    values = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))
    config = load_config(CONFIG_PATH)
    assert set(values) == {"system", "imem", "dmem", "l1d", "bus", "display", "instruction"}
    for name, component in (
        ("system", config.system),
        ("imem", config.imem),
        ("dmem", config.dmem),
        ("bus", config.bus),
        ("display", config.display),
    ):
        assert set(values[name]) == {field.name for field in fields(component)} - {"keeping_event"}
    assert set(values["l1d"]) == {
        "size",
        "line_size",
        "assoc",
        "lookup_latency",
        "snoop_latency",
        "replacement",
    }
    assert set(values["instruction"]) == {"latency"}
    assert values["instruction"]["latency"] == DEFAULT_INSTRUCTION_LATENCIES


def test_matmul_expansion_preserves_effective_settings():
    config = load_config(CONFIG_PATH)
    defaults = Config()
    assert config.system == replace(defaults.system, num_cores=2, max_cycles=10000)
    assert config.imem == defaults.imem
    assert config.dmem == replace(defaults.dmem, read_latency=6, write_latency=6)
    assert config.cache == replace(
        defaults.cache, capacity_bytes=512, line_size_bytes=4, associativity=32
    )
    assert config.bus == defaults.bus
    assert config.display == defaults.display


def test_default_replacement_is_lru():
    assert CacheConfig().replacement == "LRU"
    assert Config.from_mapping({}).cache.replacement == "LRU"


def test_explicit_random_replacement_is_preserved():
    config = Config.from_mapping({"cache": {"replacement": "RANDOM"}})
    assert config.cache.replacement == "RANDOM"


def test_original_l1d_geometry(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("l1d:\n  size: '2^9'\n  line_size: '2^4'\n  assoc: 32\n")
    config = load_config(path)
    assert config.cache.capacity_bytes == 512
    assert config.cache.line_size_bytes == 16
    assert config.cache.associativity == 32
    assert config.cache.num_sets == 1
    assert config.cache.replacement == "LRU"


@pytest.mark.parametrize(
    "text, error",
    [
        ("l1d: {}\ncache: {}", ValueError),
        ("l1d: 32", TypeError),
        ("l1d:\n  size: '2^5'\n  assoc: 32", ValueError),
        ("l1d:\n  typo: 1", TypeError),
    ],
)
def test_invalid_original_geometry(tmp_path, text, error):
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(error):
        load_config(path)
