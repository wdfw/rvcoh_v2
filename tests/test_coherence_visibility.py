"""A single writer's update is visible only when caches maintain coherence."""

from dataclasses import replace

import pytest

from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System
from tests.helpers import pending_events
from tests.program_paths import EXAMPLE_ROOT, fixture_config

CASE = EXAMPLE_ROOT / "programs/scenarios/coherence_visibility"


def test_visibility_uses_standard_stdio_and_c_busy_wait():
    image = ELFLoader(CASE / "main.elf").parse()
    assert {"printf", "stdout", "stdout_put"} <= image.symbols.keys()
    assert not {"print_str", "print_int", "sys_write", "nanosleep"} & image.symbols.keys()
    source = (CASE / "main.c").read_text(encoding="utf-8")
    assert "#include <stdio.h>" in source
    assert "volatile unsigned int i" in source
    assert "__asm__" not in source and "rvcoh.h" not in source
    assert image.source_at(image.symbols["main"]).path == "main.c"


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_reader_observes_update_and_reset_replays(protocol):
    config = load_config(fixture_config(CASE))
    config = replace(config, system=replace(config.system, protocol=protocol))
    system = System(config, ELFLoader(CASE / "main.elf"))
    address = system.image.symbols["shared_value"]
    expected = 0 if protocol == "NONE" else 1234
    cycles = None
    for _ in range(2):
        assert system.dmem.peek(address, 4) == 0
        system.run()
        assert system.finished and not system.failed
        assert [hart.exit_code for hart in system.harts] == [0, 0]
        assert not pending_events(system)
        assert sorted(system.console.take_output_lines()) == [
            (0, b"writer=1234"),
            (1, f"before=0 after={expected}".encode()),
        ]
        assert [cache.peek(address, 4) for cache in system.caches] == [1234, expected]
        assert system.dmem.peek(address, 4) == (1234 if protocol in ("MSI", "MESI") else 0)
        if cycles is not None:
            assert system.cycle == cycles
        cycles = system.cycle
        system.reset()
