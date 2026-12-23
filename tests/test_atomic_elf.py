"""Compare compiled atomic addition with ordinary shared increments."""

from dataclasses import replace

import pytest

from src.config import load_config
from src.cpu.decoder import decode
from src.memory.loader import ELFLoader
from src.system import System
from tests.helpers import pending_events
from tests.program_paths import EXAMPLE_ROOT, fixture_config

CASE = EXAMPLE_ROOT / "programs/scenarios/atomic"


def test_compiled_elf_contains_atomic_and_ordinary_accesses():
    image = ELFLoader(CASE / "main.elf").parse()
    instructions = [
        decode(int.from_bytes(segment.data[offset : offset + 4], "little"))
        for segment in image.segments
        if segment.flags & 1
        for offset in range(0, len(segment.data), 4)
    ]
    operations = {inst.op for inst in instructions}
    assert {"AMOADD.W", "LW", "ADDI", "SW"} <= operations
    assert not {"LR.W", "SC.W"} & operations


@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
@pytest.mark.parametrize("cores", [1, 2, 4])
def test_atomic_and_ordinary_counters(mode, cores):
    config = load_config(fixture_config(CASE))
    config = replace(
        config,
        system=replace(
            config.system,
            num_cores=cores,
            use_cache=mode != "DIRECT",
            protocol="NONE" if mode == "DIRECT" else mode,
        ),
    )
    system = System(config, ELFLoader(CASE / "main.elf"))
    system.run()
    assert system.finished and not system.failed and not pending_events(system)
    assert [hart.exit_code for hart in system.harts] == [0] * cores
    expected = cores * 100
    assert system.dmem.peek(system.image.symbols["atomic_counter"], 4) == expected
    normal = system.peek(system.image.symbols["normal_counter"], 4, hart_id=0)
    assert 0 < normal <= expected
    if cores == 1:
        assert normal == expected
    assert system.dmem.peek(system.image.symbols["completed_harts"], 4) == cores
    assert system.console.output_lines == [
        (0, f"Atomic: {expected}".encode()),
        (0, f"Normal: {normal}".encode()),
    ]
    assert not system.dmem._reservations
    print(f"{mode}, {cores} Harts: cycle={system.cycle}, atomic={expected}, normal={normal}")
