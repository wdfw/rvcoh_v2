"""SnoopBus adds coherence while reusing Bus transfers and direct-memory access."""

import pytest

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    CoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.config import BusConfig, CacheConfig, Config
from src.config.memory import DmemConfig
from src.memory.memory import DMEM_BASE, DataMemory
from src.system import System
from tests.test_cache import run
from tests.test_system import EXIT, make_system
from tests.test_system_cache import build


def test_snoop_bus_inherits_base_transfer_methods():
    assert issubclass(SnoopBus, Bus)
    assert SnoopBus.request_read is Bus.request_read
    assert SnoopBus.request_write is Bus.request_write
    assert SnoopBus.peek is Bus.peek
    assert SnoopBus._transfer is Bus._transfer
    bus = Bus(BusConfig(), DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)))
    assert not hasattr(bus, "caches") and not hasattr(bus, "busy_lines")


@pytest.mark.parametrize("bus_type", [Bus, SnoopBus])
def test_direct_memory_access_keeps_same_data_and_timing(bus_type):
    kwargs = {"protocol": MSICoherentProtocol()} if bus_type is SnoopBus else {}
    bus = bus_type(
        BusConfig(latency=2),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        **kwargs,
    )
    _, writes = run(bus.request_write(DMEM_BASE, 42, 4))
    value, reads = run(bus.request_read(DMEM_BASE, 4))
    assert value == bus.peek(DMEM_BASE, 4) == 42
    assert [e.required_cycles for e in writes] == [2, 3]
    assert [e.required_cycles for e in reads] == [2, 3]


def test_system_selects_bus_for_memory_path():
    direct = make_system(EXIT)
    cached = build(EXIT)
    assert type(direct.bus) is Bus
    assert type(cached.bus) is SnoopBus
    assert type(cached.caches[0]) is CoherentCache
    assert cached.caches[0].bus is cached.bus
    assert cached.harts[0].memory_port is cached.caches[0]
    assert cached.bus.caches == cached.caches
    assert direct.run() == cached.run() == 3


@pytest.mark.parametrize("use_cache", [False, True])
@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_system_config_controls_cache_and_protocol_through_reset(use_cache, protocol):
    config = Config.from_mapping({"system": {"use_cache": use_cache, "protocol": protocol}})
    assert config.system.protocol == protocol
    system = System(config, make_system(EXIT)._loader)
    for _ in range(2):
        assert type(system.bus) is (SnoopBus if use_cache else Bus)
        assert len(system.caches) == (1 if use_cache else 0)
        if use_cache:
            assert system.bus.protocol is system.caches[0].protocol
            assert type(system.bus.protocol).__name__ == f"{protocol}CoherentProtocol"
        else:
            assert system.harts[0].memory_port is system.bus
        system.run()
        assert system.finished and not system.failed
        system.reset()


def test_cache_protocol_is_explicit_not_inferred_from_bus():
    bus_protocol, cache_protocol = MSICoherentProtocol(), MOESICoherentProtocol()
    bus = SnoopBus(
        BusConfig(),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=bus_protocol,
    )
    cache = CoherentCache(CacheConfig(), bus, protocol=cache_protocol)
    assert bus.protocol is bus_protocol
    assert cache.protocol is cache_protocol


def test_components_call_injected_protocol_without_registry_lookup():
    calls = []

    class RecordingProtocol(MSICoherentProtocol):
        def cpu_transaction(self, state, operation):
            calls.append("cpu_transaction")
            return super().cpu_transaction(state, operation)

        def snoop(self, state, transaction):
            calls.append("snoop")
            return super().snoop(state, transaction)

        def fill_state(self, transaction, shared=False):
            calls.append("fill_state")
            return super().fill_state(transaction, shared)

    protocol = RecordingProtocol()
    bus = SnoopBus(
        BusConfig(),
        DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
        protocol=protocol,
    )
    first, second = [CoherentCache(CacheConfig(), bus, protocol=protocol) for _ in range(2)]
    run(first.request_write(DMEM_BASE, 42, 4))
    assert run(second.request_read(DMEM_BASE, 4))[0] == 42
    assert calls == ["cpu_transaction", "fill_state", "cpu_transaction", "snoop", "fill_state"]


@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_system_assigns_protocol_to_every_cache(protocol):
    config = Config.from_mapping({"system": {"num_cores": 4, "protocol": protocol}})
    system = System(config, make_system(EXIT)._loader)
    assert type(system.bus.protocol).__name__ == f"{protocol}CoherentProtocol"
    assert isinstance(system.bus.protocol, CoherentProtocol)
    assert len(system.caches) == 4
    assert all(cache.protocol is system.bus.protocol for cache in system.caches)
