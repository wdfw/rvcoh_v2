"""Directional DMEM timing, strict config schema, and cache write-back routing."""

from dataclasses import fields, replace
from pathlib import Path

import pytest
import yaml

from src.bus.bus import Bus
from src.bus.snoop_bus import SnoopBus
from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.cache.coherent_protocol import (
    MESICoherentProtocol,
    MOESICoherentProtocol,
    MSICoherentProtocol,
)
from src.config import BusConfig, CacheConfig, Config, DmemConfig, load_config
from src.core.atomic import AtomicOperation
from src.core.event import EventComponent
from src.memory.memory import DataMemory
from tests.helpers import run_task


@pytest.mark.parametrize("read,write", [(0, 0), (0, 7), (3, 0), (3, 7)])
@pytest.mark.parametrize("operation", ["read", "write", "lr", "sc", "failed_sc", "atomic"])
def test_each_operation_uses_its_direction_and_commits_after_wait(read, write, operation):
    memory = DataMemory(DmemConfig(base_address=0, size=64, read_latency=read, write_latency=write))
    memory.write(0, 5, 4)
    if operation == "sc":
        run_task(memory.request_load_reserved(0, 1))
    tasks = {
        "read": lambda: memory.request_read(0, 4),
        "write": lambda: memory.request_write(0, 9, 4),
        "lr": lambda: memory.request_load_reserved(0, 1),
        "sc": lambda: memory.request_store_conditional(0, 9, 1),
        "failed_sc": lambda: memory.request_store_conditional(0, 9, 1),
        "atomic": lambda: memory.request_atomic(0, AtomicOperation.ADD, 4),
    }
    task = tasks[operation]()
    event = next(task)
    expected = (
        read + write if operation == "atomic" else read if operation in ("read", "lr") else write
    )
    assert event.required_cycles == expected
    assert memory.peek(0, 4) == 5
    if operation == "atomic":
        assert all(cell.state.locked for cell in memory._data[:4])
        waiter = memory.request_read(0, 4)
        assert next(waiter).operation.value == "wait"
        waiter.close()
    event.start(10)
    if expected:
        assert not event.done(10 + expected - 1)
    assert event.done(10 + expected)
    value = run_task(task)
    assert memory.peek(0, 4) == (9 if operation in ("write", "sc", "atomic") else 5)
    assert (
        value
        == {"read": 5, "write": None, "lr": 5, "sc": 0, "failed_sc": 1, "atomic": 5}[operation]
    )
    assert all(not cell.state.locked and not cell.state.active_accesses for cell in memory._data)
    memory.reset()
    assert (memory.read_latency, memory.write_latency) == (read, write)


def test_miss_reads_and_dirty_writebacks_use_different_latencies():
    memory = DataMemory(DmemConfig(base_address=0, size=64, read_latency=3, write_latency=7))
    cache = Cache(
        CacheConfig(capacity_bytes=16, line_size_bytes=16, associativity=1, latency=1),
        Bus(BusConfig(latency=2), memory),
    )
    miss = list(cache.request_read(0, 4))
    assert [event.required_cycles for event in miss] == [1, 2, 3]
    hit = list(cache.request_write(0, 9, 4))
    assert [event.required_cycles for event in hit] == [1]
    eviction = list(cache.request_read(16, 4))
    memory_events = [event for event in eviction if event.component is EventComponent.MEMORY]
    assert [(event.operation.value, event.required_cycles) for event in memory_events] == [
        ("write", 7),
        ("read", 3),
    ]
    assert memory.peek(0, 4) == 9


@pytest.mark.parametrize(
    "protocol_type", [MSICoherentProtocol, MESICoherentProtocol, MOESICoherentProtocol]
)
def test_dirty_snoop_and_atomic_forwarding_keep_directional_timing(protocol_type):
    memory = DataMemory(DmemConfig(base_address=0, size=64, read_latency=3, write_latency=7))
    protocol = protocol_type()
    bus = SnoopBus(BusConfig(latency=2), memory, protocol=protocol)
    geometry = CacheConfig(capacity_bytes=16, line_size_bytes=16, associativity=1, latency=1)
    owner, peer = [CoherentCache(geometry, bus, protocol=protocol, hart_id=i) for i in range(2)]
    run_task(owner.request_write(0, 9, 4))
    events = list(peer.request_read(0, 4))
    writes = [event for event in events if event.component is EventComponent.MEMORY]
    assert [event.required_cycles for event in writes] == (
        [] if protocol_type is MOESICoherentProtocol else [7]
    )
    assert peer.peek(0, 4) == 9
    events = list(peer.request_atomic(0, AtomicOperation.ADD, 1))
    memory_events = [event for event in events if event.component is EventComponent.MEMORY]
    assert [event.required_cycles for event in memory_events] == (
        [7, 10] if protocol_type is MOESICoherentProtocol else [10]
    )
    assert memory.peek(0, 4) == 10
    assert not bus.busy_lines


@pytest.mark.parametrize("field", ["read_latency", "write_latency"])
@pytest.mark.parametrize("value", [-1, None, True, 1.5, "3"])
def test_directional_latency_requires_a_nonnegative_integer(field, value):
    with pytest.raises((TypeError, ValueError), match=field):
        Config.from_mapping({"dmem": {field: value}})


def test_old_latency_is_not_a_field_or_accepted_alias():
    assert "latency" not in {field.name for field in fields(DmemConfig)}
    assert not hasattr(DmemConfig(), "latency")
    with pytest.raises(TypeError, match="latency"):
        Config.from_mapping({"dmem": {"latency": 3}})
    config = replace(DmemConfig(), read_latency=2, write_latency=9)
    assert (config.read_latency, config.write_latency) == (2, 9)


def test_project_yaml_configs_use_only_directional_memory_latencies():
    root = Path(__file__).resolve().parents[1]
    paths = []
    for folder in ("src/ui/config", "tests/configs", "experiment", "reference", "output"):
        for suffix in ("*.yaml", "*.yml"):
            paths.extend((root / folder).rglob(suffix))
    assert paths
    for path in paths:
        values = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(values, dict):
            continue
        config = values.get("config", values)
        if not isinstance(config, dict) or "dmem" not in config:
            continue
        assert "latency" not in config["dmem"], str(path)
        assert {"read_latency", "write_latency"} <= config["dmem"].keys(), str(path)
        if "config" in values:
            Config.from_mapping(config).validate()
        else:
            load_config(path).validate()
