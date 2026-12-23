"""Hart-to-cache wiring, event scheduling, reset and single-Hart golden comparisons."""

from dataclasses import replace

import pytest

from src.cache.cache import Cache
from src.cache.coherent_cache import CoherentCache
from src.config import (
    BusConfig,
    CacheConfig,
    Config,
    DmemConfig,
    InstructionConfig,
    SystemConfig,
)
from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.core.event import Event, EventComponent
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE
from src.system import System
from tests.helpers import pending_events, run_task
from tests.program_paths import EXAMPLE_ROOT
from tests.test_loader import make_elf
from tests.test_msi import check_invariants
from tests.test_system import EXIT, LOAD, STORE

PROGRAMS = EXAMPLE_ROOT / "programs"


@pytest.mark.parametrize("cores", [1, 2, 4])
@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
def test_harts_and_private_caches_are_created_together(cores, mode):
    code = b"".join(word.to_bytes(4, "little") for word in EXIT)
    config = Config(
        system=SystemConfig(
            num_cores=cores,
            use_cache=mode != "DIRECT",
            protocol="NONE" if mode == "DIRECT" else mode,
        )
    )
    system = System(config, ELFLoader(bytes(make_elf([(0, code, len(code), 5)], entry=0))))
    assert len(system.harts) == cores
    assert len(system.caches) == (0 if mode == "DIRECT" else cores)
    assert len({id(cache) for cache in system.caches}) == len(system.caches)
    for hart_id, hart in enumerate(system.harts):
        assert hart.hart_id == hart_id
        assert hart.imem is system.imem and hart.console is system.console
        assert hart.read_reg(2) == system.dmem.end_address - hart_id * config.dmem.stack_size
        if mode == "DIRECT":
            assert hart.memory_port is system.bus
        else:
            cache = system.caches[hart_id]
            assert hart.memory_port is cache
            assert cache.hart_id == hart_id and cache.bus is system.bus
            assert cache.config is config.cache
            assert type(cache) is (Cache if mode == "NONE" else CoherentCache)
            if mode != "NONE":
                assert cache.protocol is system.bus.protocol
    if mode not in ("DIRECT", "NONE"):
        assert system.bus.caches == system.caches
    system.run()
    assert system.finished and not system.failed


def build(words, *, latency=0, cores=1, size=64, limit=None):
    data = b"".join(word.to_bytes(4, "little") for word in words)
    config = Config(
        system=SystemConfig(num_cores=cores, max_cycles=limit),
        cache=CacheConfig(
            capacity_bytes=size, line_size_bytes=16, associativity=1, lookup_latency=latency
        ),
        bus=BusConfig(request_latency=2, response_latency=0),
        dmem=DmemConfig(read_latency=3, write_latency=3),
        instruction=InstructionConfig(dict.fromkeys(DEFAULT_INSTRUCTION_LATENCIES, 1)),
    )
    return System(config, ELFLoader(bytes(make_elf([(0, data, len(data), 5)], entry=0))))


@pytest.mark.parametrize("latency", [0, 2])
def test_miss_then_hit_commits_dirty_data_with_no_extra_cycle(latency):
    system = build([STORE, LOAD, *EXIT], latency=latency)
    hart = system.harts[0]
    assert hart.memory_port is system.caches[0]
    assert hart.memory_port.bus is system.bus
    assert system.bus.dmem is system.dmem
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 42)
    system.run(5 + latency)
    assert hart.pc == 0 and system.caches[0].lookup_line(DMEM_BASE).is_miss()
    system.step()
    assert hart.pc == 4 and system.peek(DMEM_BASE, 4) == 42
    assert system.dmem.peek(DMEM_BASE, 4) == 0
    system.run()
    assert hart.read_reg(3) == 42 and system.cycle == 10 + 2 * latency
    events = [event for _, event in system.events]
    caches = [event for event in events if event.message.startswith("Cache")]
    assert len(caches) == 2
    assert "write miss" in caches[0].message and "read hit" in caches[1].message
    assert all(e.completed_cycle - e.start_cycle == latency for e in caches)
    assert sum(e.required_cycles for e in events) == system.cycle
    assert sum(e.message.startswith("DMEM") for e in events) == 1


def test_dirty_eviction_uses_system_scheduler_for_writeback_and_fill():
    system = build([STORE, 0x01008093, STORE, *EXIT], size=16)  # ADDI x1,x1,16
    system.harts[0].write_reg(1, DMEM_BASE)
    system.harts[0].write_reg(2, 99)
    assert system.run() == 21
    assert system.dmem.peek(DMEM_BASE, 4) == 99
    assert system.dmem.peek(DMEM_BASE + 16, 4) == 0
    assert system.peek(DMEM_BASE + 16, 4) == 99
    memory_events = [e.message for _, e in system.events if e.message.startswith("DMEM")]
    assert memory_events == [
        "DMEM read 0x80000000, size=16",
        "DMEM write 0x80000000, size=16",
        "DMEM read 0x80000010, size=16",
    ]


@pytest.mark.parametrize("cycles", [2, 6, 7, 8, 9])
def test_reset_cancels_cache_waits_and_discards_dirty_lines(cycles):
    system = build([STORE, LOAD, *EXIT], latency=2)
    hart = system.harts[0]
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 42)
    system.run(cycles)
    tasks = list(system.active_transactions)
    cache = system.caches[0]
    system.reset()
    assert system.caches[0] is hart.memory_port is cache
    assert system.cycle == 0 and pending_events(system) == [] and system.events == []
    assert all(task.task.gi_frame is None for task in tasks)
    assert all(not line.valid for lines in cache.sets for line in lines)
    assert system.peek(DMEM_BASE, 4) == 0
    hart.write_reg(1, DMEM_BASE)
    hart.write_reg(2, 42)
    assert system.run() == 14
    assert hart.read_reg(3) == 42


def test_timeout_leaves_pending_cache_lookup_uncommitted():
    system = build([STORE, *EXIT], latency=2, limit=2)
    system.harts[0].write_reg(1, DMEM_BASE)
    system.harts[0].write_reg(2, 42)
    with pytest.raises(TimeoutError):
        system.run()
    assert system.harts[0].pc == 0
    assert pending_events(system)[0][1].message.startswith("Cache write miss")
    assert system.peek(DMEM_BASE, 4) == 0


def test_shared_line_writes_and_later_reads_are_coherent():
    system = build([STORE, LOAD, *EXIT], cores=2)
    for i, hart in enumerate(system.harts):
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 11 + i)
    system.run()
    assert system.caches[0] is not system.caches[1]
    assert [hart.read_reg(3) for hart in system.harts] == [12, 12]
    assert [system.peek(DMEM_BASE, 4, hart_id=i) for i in range(2)] == [12, 12]
    assert system.dmem.peek(DMEM_BASE, 4) == 12
    assert not system.bus.busy_lines


@pytest.mark.parametrize("cycles", [1, 2, 5, 6, 7, 8, 9, 10])
def test_reset_cancels_coherence_owners_and_waiters(cycles):
    system = build([STORE, LOAD, *EXIT], cores=2)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    system.run(cycles)
    tasks = list(system.active_transactions)
    system.reset()
    assert not system.bus.busy_lines
    assert system.bus.caches == system.caches
    assert all(task.task.gi_frame is None for task in tasks)
    assert all(not line.valid for c in system.caches for ways in c.sets for line in ways)
    for hart in system.harts:
        hart.write_reg(1, DMEM_BASE)
        hart.write_reg(2, 42)
    system.run()
    assert all(hart.read_reg(3) == 42 for hart in system.harts)
    check_invariants(system.caches, system.bus)


@pytest.mark.parametrize("cpu_latency", [0, 1])
@pytest.mark.parametrize("size", [16, 64, 1024])
@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_two_harts_elf_coherent_memory_matches_direct_and_replays(cpu_latency, size, protocol):
    config = Config(
        system=SystemConfig(num_cores=2, max_cycles=100000, protocol=protocol),
        cache=CacheConfig(capacity_bytes=size, line_size_bytes=16, associativity=1),
        instruction=InstructionConfig(dict.fromkeys(DEFAULT_INSTRUCTION_LATENCIES, cpu_latency)),
    )
    loader = ELFLoader(PROGRAMS / "scenarios/two_harts/main.elf")
    direct_config = replace(config, system=replace(config.system, use_cache=False))
    cached, direct = System(config, loader), System(direct_config, loader)
    direct.run()
    expected = direct.dmem.peek(DMEM_BASE, len(direct.dmem), read_byte=True)
    output = sorted(direct.console.take_output_lines())
    history = None
    for _ in range(2):
        while not cached.finished:
            cached.step()
            check_invariants(cached.caches, cached.bus)
        assert not cached.failed
        assert [h.regs for h in cached.harts] == [h.regs for h in direct.harts]
        assert sorted(cached.console.take_output_lines()) == output
        if history is not None:
            assert cached.events == history
        history = list(cached.events)
        for cache in cached.caches:
            run_task(cache.flush())
        assert cached.dmem.peek(DMEM_BASE, len(cached.dmem), read_byte=True) == expected
        cached.reset()


def test_dump_uses_plain_cache_events_without_miss_status(capsys):
    system = build([LOAD, LOAD, *EXIT])
    system.harts[0].write_reg(1, DMEM_BASE)
    system.run()
    events = [e for _, e in system.events if e.component is EventComponent.CACHE]
    assert len(events) == 2 and all(type(event) is Event for event in events)
    assert all(not hasattr(event, "miss_status") for event in events)
    lines = [line for line in system.dump().splitlines() if "Cache read" in line]
    assert "Cache read miss" in lines[0]
    assert "Cache read hit" in lines[1]
    assert "miss_status=" not in system.dump()
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("case", ["scenarios/hello_harts", "isa_tests/rv32im"])
@pytest.mark.parametrize("geometry", [(16, 4, 1), (64, 16, 2), (1024, 16, 2)])
@pytest.mark.parametrize("protocol", ["MSI", "MESI", "MOESI"])
def test_cached_single_hart_matches_direct_memory_and_replays(case, geometry, protocol):
    size, line_size_bytes, associativity = geometry
    config = Config(
        cache=CacheConfig(
            capacity_bytes=size,
            line_size_bytes=line_size_bytes,
            associativity=associativity,
        ),
        system=SystemConfig(max_cycles=100000, protocol=protocol, seed=17),
    )
    loader = ELFLoader(PROGRAMS / case / "main.elf")
    cached = System(config, loader)
    direct_config = replace(config, system=replace(config.system, use_cache=False))
    direct = System(direct_config, loader)
    cached.run()
    direct.run()
    assert cached.finished and direct.finished and not cached.failed and not direct.failed
    assert cached.harts[0].regs == direct.harts[0].regs
    output = cached.console.take_output_lines()
    assert output == direct.console.take_output_lines()
    expected = direct.peek(config.dmem.base_address, config.dmem.size, read_byte=True)
    assert cached.peek(config.dmem.base_address, config.dmem.size, read_byte=True) == expected
    events = list(cached.events)
    cycles = cached.cycle
    cached.reset()
    assert cached.run() == cycles
    assert cached.events == events
    assert cached.console.take_output_lines() == output
