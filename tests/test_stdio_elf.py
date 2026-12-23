"""Real Picolibc stdout uses only write/exit and preserves per-Hart lines."""

from dataclasses import replace

import pytest

from src.config import load_config
from src.cpu.hart import Hart
from src.memory.loader import ELFLoader
from src.system import System
from src.ui.terminal_panel import TerminalPanel
from tests.program_paths import EXAMPLE_ROOT, fixture_config

CASE = EXAMPLE_ROOT / "programs/scenarios/hello_harts"


def make_stdio_system(cores, mode):
    config = load_config(fixture_config(CASE))
    settings = replace(
        config.system,
        num_cores=cores,
        max_cycles=100000,
        use_cache=mode != "DIRECT",
        protocol="NONE" if mode == "DIRECT" else mode,
    )
    return System(replace(config, system=settings), ELFLoader(CASE / "main.elf"))


@pytest.mark.parametrize(
    "cores,mode",
    [
        (1, "MSI"),
        (2, "MSI"),
        (3, "MSI"),
        (4, "MSI"),
        (2, "DIRECT"),
        (2, "NONE"),
        (2, "MESI"),
        (2, "MOESI"),
    ],
)
def test_standard_stdout(cores, mode, monkeypatch):
    calls = []
    execute = Hart.execute

    def observe(hart, instruction):
        if instruction.op == "ECALL":
            calls.append((hart.read_reg(17), hart.read_reg(10)))
        return (yield from execute(hart, instruction))

    monkeypatch.setattr(Hart, "execute", observe)
    system = make_stdio_system(cores, mode)
    system.run()
    assert system.finished and not system.failed
    assert set(calls) == {(64, 1), (93, 0)}
    for hart in range(cores):
        assert [data for owner, data in system.console.output_lines if owner == hart] == [
            f"Hello from Hart {hart}".encode(),
            b"OK",
            b"done",
        ]
    assert system.console.output_buffers == {}
    assert len(TerminalPanel(system.console).lines()) == cores * 3
    assert all(0 <= row.cycle <= system.cycle for row in system.console.display_lines)
    if cores == 2 and mode == "MSI":
        before = system.console.display_lines.copy()
        system.reset()
        system.run()
        assert system.console.display_lines == before


def test_standard_library_not_mini_lib():
    image = ELFLoader(CASE / "main.elf").parse()
    assert {"printf", "fwrite", "stdout", "stdout_put"} <= image.symbols.keys()
    assert not {"print_str", "sys_write", "stdin", "stderr", "_sbrk"} & image.symbols.keys()
    linker_map = (CASE / "main.map").read_text(encoding="utf-8")
    assert "libc.a(" in linker_map and "mini_lib.c" not in linker_map
