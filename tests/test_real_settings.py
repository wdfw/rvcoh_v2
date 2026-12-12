"""Validate the sourced preset and its additive cache timing mapping."""

import math
from pathlib import Path

import pytest
import yaml

from src.bus.bus import Bus
from src.cache.cache import Cache
from src.config import load_config
from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.memory.memory import DataMemory

FOLDER = Path(__file__).resolve().parents[1] / "src/ui/config"


def test_real_preset_changes_only_latency_fields():
    real = yaml.safe_load((FOLDER / "real_settings.yaml").read_text(encoding="utf-8"))
    default = yaml.safe_load((FOLDER / "default_settings.yaml").read_text(encoding="utf-8"))
    assert "paths" not in real and "config" not in real
    assert real["instruction"]["latency"].keys() == DEFAULT_INSTRUCTION_LATENCIES.keys()
    load_config(FOLDER / "real_settings.yaml").validate()
    for key in ("read_latency", "write_latency"):
        real["dmem"][key] = default["config"]["dmem"][key]
    for section in ("cache", "bus", "instruction"):
        real[section]["latency"] = default["config"][section]["latency"]
    from src.config import Config
    from src.ui.config_form import config_to_mapping

    assert config_to_mapping(Config.from_mapping(real)) == config_to_mapping(
        Config.from_mapping(default["config"])
    )


@pytest.mark.parametrize(
    "op,size,total", [("LW", 4, 2), ("LH", 2, 3), ("LB", 1, 3), ("LHU", 2, 3), ("LBU", 1, 3)]
)
def test_actual_cache_hit_does_not_double_count_load_latency(op, size, total):
    config = load_config(FOLDER / "real_settings.yaml")
    cache = Cache(config.cache, Bus(config.bus, DataMemory(config.dmem)))
    miss = list(cache.request_read(config.dmem.base_address, size))
    hit = list(cache.request_read(config.dmem.base_address, size))
    assert sum(event.required_cycles for event in miss) == 1 + 3 + 47
    assert config.instruction.latency(op) + sum(event.required_cycles for event in hit) == total


def test_reference_arithmetic_and_memory_conversion():
    config = load_config(FOLDER / "real_settings.yaml")
    for op in ("MUL", "MULH", "MULHSU", "MULHU"):
        assert config.instruction.latency(op) == 3
    for op in ("DIV", "DIVU", "REM", "REMU"):
        assert config.instruction.latency(op) == 35
    assert config.dmem.read_latency == math.ceil((3 * 11 * 1.25 + 8 / 1.6) / 1.0)


def test_bus_latency_is_mean_of_three_reference_request_paths():
    config = load_config(FOLDER / "real_settings.yaml")
    crossbar_request_cycles = 2
    register_slice_cycles = 1
    scenarios = [crossbar_request_cycles + count * register_slice_cycles for count in (0, 1, 2)]
    assert scenarios == [2, 3, 4]
    assert config.bus.latency == math.ceil(sum(scenarios) / len(scenarios)) == 3
    bus = Bus(config.bus, DataMemory(config.dmem))
    events = list(bus.request_read(config.dmem.base_address, 4))
    assert events[0].required_cycles == 3
    assert sum(event.required_cycles for event in events) == 3 + 47
