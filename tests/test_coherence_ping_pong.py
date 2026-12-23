"""Run the same shared-line ELF under all three coherence protocols."""

from collections import Counter
from dataclasses import replace

import pytest

from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System
from tests.helpers import pending_events
from tests.program_paths import EXAMPLE_ROOT, fixture_config

CASE = EXAMPLE_ROOT / "programs/scenarios/coherence_ping_pong"


@pytest.mark.parametrize(
    "protocol,cycles,reads,upgrades,writebacks",
    [
        ("MSI", 236261, 8002, 8000, 8000),
        ("MESI", 236261, 8002, 8000, 8000),
        ("MOESI", 86262, 8002, 8000, 0),
    ],
)
def test_shared_line_ping_pong(protocol, cycles, reads, upgrades, writebacks):
    config = load_config(fixture_config(CASE))
    config = replace(config, system=replace(config.system, protocol=protocol))
    system = System(config, ELFLoader(CASE / "main.elf"))
    system.run()
    assert system.finished and not system.failed
    assert [hart.exit_code for hart in system.harts] == [0, 0]
    assert system.cycle == cycles
    assert not pending_events(system)
    address = system.image.symbols["shared"]
    assert address % config.cache.line_size_bytes == 0
    for hart_id in range(2):
        assert [data for owner, data in system.console.output_lines if owner == hart_id] == [
            b"2000",
            b"3000",
            b"2001000",
            b"0",
        ]
        assert [system.peek(address + i * 4, 4, hart_id=hart_id) for i in range(4)] == [
            0,
            2000,
            3000,
            2001000,
        ]
    events = Counter(
        " ".join(event.message.split()[:2])
        for _, event in system.events
        if f"0x{address:08x}," in event.message
    )
    assert events["Bus BusRd"] == reads
    assert events["Bus BusUpgr"] == upgrades
    assert events["DMEM write"] == writebacks
    print(
        f"{protocol}: cycles={system.cycle}, BusRd={reads}, "
        f"BusUpgr={upgrades}, DMEM_write={writebacks}"
    )


def test_ping_pong_uses_standard_stdio():
    image = ELFLoader(CASE / "main.elf").parse()
    assert {"printf", "stdout", "stdout_put"} <= image.symbols.keys()
    assert not {"print_str", "print_int", "sys_write"} & image.symbols.keys()
    source = (CASE / "main.c").read_text(encoding="utf-8")
    assert "#include <stdio.h>" in source and "rvcoh.h" not in source
    assert "_Alignas" not in source and "RVCOH_ALIGNED" not in source
    assert image.source_at(image.symbols["main"]).path == "main.c"
