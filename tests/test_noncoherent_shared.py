"""Ordinary private caches retain independent copies of shared data."""

from dataclasses import replace

import pytest

from src.bus.bus import Bus
from src.cache.cache import Cache
from src.config import Config, SystemConfig, load_config
from src.memory.loader import ELFLoader
from src.system import System
from tests.helpers import pending_events
from tests.program_paths import EXAMPLE_ROOT, fixture_config
from tests.test_system import EXIT, make_system

CASE = EXAMPLE_ROOT / "programs/scenarios/noncoherent_shared"


@pytest.mark.parametrize("use_cache", [False, True])
def test_none_protocol_selects_plain_bus_and_optional_private_caches(use_cache):
    config = Config(system=SystemConfig(num_cores=4, use_cache=use_cache, protocol="NONE"))
    system = System(config, make_system(EXIT)._loader)
    assert type(system.bus) is Bus
    assert len(system.caches) == (4 if use_cache else 0)
    for hart_id, hart in enumerate(system.harts):
        if use_cache:
            cache = system.caches[hart_id]
            assert type(cache) is Cache
            assert cache.bus is system.bus
            assert hart.memory_port is cache
        else:
            assert hart.memory_port is system.bus
    system.run()
    assert system.finished and not system.failed


def test_shared_counter_stays_private_and_replays_after_reset():
    config = load_config(fixture_config(CASE))
    config = replace(config, system=replace(config.system, protocol="NONE"))
    system = System(config, ELFLoader(CASE / "main.elf"))
    address = system.image.symbols["shared_counter"]
    cycles = None
    for _ in range(2):
        assert system.dmem.peek(address, 4) == 0
        assert all(
            not line.valid for cache in system.caches for ways in cache.sets for line in ways
        )
        system.run()
        assert system.finished and not system.failed
        assert [hart.exit_code for hart in system.harts] == [0, 0]
        assert not pending_events(system)
        assert sorted(system.console.take_output_lines()) == [(0, b"1000"), (1, b"2000")]
        assert [cache.peek(address, 4) for cache in system.caches] == [1000, 2000]
        assert all(cache.lookup_line(address).dirty for cache in system.caches)
        assert system.dmem.peek(address, 4) == 0
        assert not any(
            "BusRd" in event.message or "BusUpgr" in event.message for _, event in system.events
        )
        if cycles is not None:
            assert system.cycle == cycles
        cycles = system.cycle
        system.reset()
