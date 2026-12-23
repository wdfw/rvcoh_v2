"""Load real ELF programs and run them through the integrated System."""

import pytest

from src.config import BusConfig, Config, DmemConfig, SystemConfig
from src.memory.loader import ELFLoader
from src.system import System
from tests.helpers import pending_events
from tests.program_paths import EXAMPLE_ROOT

PROGRAMS = EXAMPLE_ROOT / "programs"
CASES = [
    ("scenarios/two_harts", 2),
    ("scenarios/hello_harts", 1),
    ("scenarios/shared_data", 2),
    ("isa_tests/rv32im", 1),
]


@pytest.mark.parametrize("case,cores", CASES)
@pytest.mark.parametrize("bus_latency,memory_latency", [(0, 3), (2, 20)])
def test_real_elf_executes_to_success(case, cores, bus_latency, memory_latency):
    loader = ELFLoader(PROGRAMS / case / "main.elf")
    config = Config(
        system=SystemConfig(num_cores=cores, max_cycles=100000, use_cache=False),
        bus=BusConfig(latency=bus_latency),
        dmem=DmemConfig(read_latency=memory_latency, write_latency=memory_latency),
    )
    system = System(config, loader)
    image, dmem, harts = system.image, system.dmem, system.harts
    assert image.symbols["_start"] == image.entry_point
    assert "main" in image.symbols
    system.run()
    assert system.finished and not system.failed and not pending_events(system)
    for hart_id in range(cores):
        events = [event for owner, event in system.events if owner == hart_id]
        assert sum(event.required_cycles for event in events) == events[-1].completed_cycle
    assert system.cycle == max(event.completed_cycle for _, event in system.events)
    assert all(hart.exited and hart.exit_code == 0 for hart in harts)
    output = system.console.take_output_lines()
    cycles = system.cycle
    registers = [list(hart.regs) for hart in harts]
    data = dmem.peek(config.dmem.base_address, len(dmem), read_byte=True)
    system.reset()
    assert system.run() == cycles
    assert system.console.take_output_lines() == output
    assert [hart.regs for hart in harts] == registers
    assert dmem.peek(config.dmem.base_address, len(dmem), read_byte=True) == data
    lines = [[line for line in output if line[0] == i] for i in range(cores)]
    if case.endswith("two_harts"):
        assert lines == [[(0, b"My Hart ID: 0")], [(1, b"My Hart ID: 1")]]
        assert [dmem.peek(image.symbols["results"] + i * 4, 4) for i in range(2)] == [12, 16]
    elif case.endswith("shared_data"):
        assert dmem.peek(image.symbols["shared_data"], 4) == 444
        assert lines == [[(0, b"shared_data = 444")], [(1, b"shared_data = 444")]]
    elif case.endswith("hello_harts"):
        assert lines == [[(0, b"Hello from Hart 0"), (0, b"OK"), (0, b"done")]]
    else:
        assert lines == [[(0, b"-2147483648"), (0, b"2147483647"), (0, b"0"), (0, b"-123")]]
