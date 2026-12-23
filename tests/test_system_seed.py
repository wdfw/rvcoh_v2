"""One system seed controls reproducible per-Hart random replacement."""

from dataclasses import fields, replace
from pathlib import Path
from random import Random

import pytest
import yaml

from src.cache.replacement_policy import LRUReplacementPolicy
from src.config import BusConfig, CacheConfig, Config, SystemConfig, load_config
from src.system import System
from src.ui.app import App
from src.ui.config_form import ConfigForm, config_to_mapping, save_yaml
from tests.helpers import run_task
from tests.test_system import EXIT, make_system

ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATHS = sorted(
    path
    for folder in ("src/ui/config", "example", "experiment", "tests/configs")
    for path in (ROOT / folder).rglob("*.yaml")
)


def seeded_system(seed, protocol="MSI", replacement="RANDOM"):
    base = make_system(EXIT, cores=4)
    config = replace(
        base.config,
        system=replace(base.config.system, use_cache=True, protocol=protocol, seed=seed),
        cache=CacheConfig(capacity_bytes=64, associativity=4, replacement=replacement),
    )
    return System(config, base.loader)


def test_seed_exists_only_in_system_config():
    assert SystemConfig().seed == 0
    for cls in (CacheConfig, BusConfig):
        assert "seed" not in {field.name for field in fields(cls)}
    mapping = config_to_mapping(Config())
    assert mapping["system"]["seed"] == 0
    assert "seed" not in mapping["cache"] and "seed" not in mapping["bus"]


@pytest.mark.parametrize("seed", [-1, True, 1.5, "7", None])
def test_invalid_system_seed_is_rejected(seed):
    with pytest.raises((ValueError, TypeError), match="system.seed"):
        Config.from_mapping({"system": {"seed": seed}})


@pytest.mark.parametrize("section", ["cache", "bus"])
def test_removed_component_seeds_are_rejected(section):
    with pytest.raises(TypeError, match="seed"):
        Config.from_mapping({section: {"seed": 0}})


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("seed", [0, 17])
def test_random_sequences_use_system_seed_and_replay_after_reset(protocol, seed):
    system = seeded_system(seed, protocol)
    expected = []
    for hart_id in range(4):
        rng = Random(seed + hart_id)
        expected.append([rng.randrange(4) for _ in range(20)])
    for _ in range(2):
        actual = [
            [cache.replacement_policy.choose_victim(4) for _ in range(20)]
            for cache in system.caches
        ]
        assert actual == expected
        assert len({tuple(sequence) for sequence in actual}) == 4
        system.reset()


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_actual_eviction_uses_system_seed(protocol):
    system = seeded_system(17, protocol)
    for cache in system.caches:
        address = system.config.dmem.base_address + cache.hart_id * 0x1000
        for line in range(5):
            run_task(cache.request_read(address + line * 16, 4))
        victim = Random(17 + cache.hart_id).randrange(4)
        assert cache.lookup_line(address + 64) is cache.sets[0][victim]
        assert cache.lookup_line(address + victim * 16).is_miss()


def test_lru_is_unchanged_by_seed():
    assert all(
        isinstance(cache.replacement_policy, LRUReplacementPolicy)
        for cache in seeded_system(17, replacement="LRU").caches
    )


def test_launcher_seed_is_only_in_system_and_round_trips(tmp_path):
    form = ConfigForm()
    assert [key for key in form.variables if key[1] == "seed"] == [("system", "seed")]
    form.variables["system", "seed"].set("0x0011")
    config = form.read()
    assert config.system.seed == 17
    path = tmp_path / "config.yaml"
    save_yaml(config, path, source=form.field_literals())
    assert load_config(path).system.seed == 17
    form.show(Config())
    assert form.variables["system", "seed"].get() == "0"


def test_launcher_mode_changes_preserve_system_seed():
    app = App(seeded_system(17))
    for mode in ("No cache", "Cache", "MSI", "MESI", "MOESI"):
        app.change_mode(mode)
        assert app.system.config.system.seed == 17
        for cache in app.system.caches:
            assert cache.replacement_policy.choose_victim(4) == Random(
                17 + cache.hart_id
            ).randrange(4)


@pytest.mark.parametrize("path", CONFIG_PATHS, ids=lambda path: str(path.relative_to(ROOT)))
def test_all_project_configs_use_system_seed(path):
    values = yaml.safe_load(path.read_text(encoding="utf-8"))
    mapping = values.get("config", values)
    assert mapping["system"]["seed"] == 0
    assert all("seed" not in mapping.get(section, {}) for section in ("cache", "l1d", "bus"))
    config = Config.from_mapping(mapping) if "config" in values else load_config(path)
    config.validate()
