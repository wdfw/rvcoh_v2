"""Real libc code executes with ordinary RV32 instructions and exit-only ECALL."""

from dataclasses import replace

import pytest

from src.config import load_config
from src.core.event import EventComponent
from src.cpu.decoder import decode
from src.cpu.hart import Hart
from src.memory.loader import ELFLoader
from src.system import System
from tests.program_paths import EXAMPLE_ROOT, fixture_config

CASE = EXAMPLE_ROOT / "programs/scenarios/c_std"


@pytest.mark.parametrize("mode", ["DIRECT", "NONE", "MSI", "MESI", "MOESI"])
def test_libc_results_and_exit_only(mode, monkeypatch, capsys):
    config = load_config(fixture_config(CASE))
    config = replace(
        config,
        system=replace(
            config.system, use_cache=mode != "DIRECT", protocol="NONE" if mode == "DIRECT" else mode
        ),
    )
    calls = []
    original = Hart.execute

    def execute(hart, instruction):
        if instruction.op == "ECALL":
            calls.append((hart.read_reg(17), hart.read_reg(10)))
        return (yield from original(hart, instruction))

    monkeypatch.setattr(Hart, "execute", execute)
    system = System(config, ELFLoader(CASE / "main.elf"))
    system.run()
    assert system.finished and not system.failed
    assert calls == [(93, 0)]
    assert capsys.readouterr().out == ""
    base = system.image.symbols["results"]
    assert [system.peek(base + i * 4, 4) for i in range(3)] == [7, 6, 0]
    executed = {e.address for _, e in system.events if e.component is EventComponent.CPU}
    for name in ("abs", "strlen", "strcmp"):
        assert system.image.symbols[name] in executed


def test_elf_contains_supported_machine_code_and_one_ecall():
    system = System(load_config(fixture_config(CASE)), ELFLoader(CASE / "main.elf"))
    instructions = []
    for segment in system.image.segments:
        if segment.flags & 1:
            assert len(segment.data) % 4 == 0
            instructions.extend(
                decode(int.from_bytes(segment.data[i : i + 4], "little"))
                for i in range(0, len(segment.data), 4)
            )
    assert sum(ins.op == "ECALL" for ins in instructions) == 1
    assert not {"printf", "malloc", "_write", "_sbrk"} & system.image.symbols.keys()
    assert system.image.source_at(system.image.symbols["main"]).path.endswith("c_std/main.c")
    linker_map = (CASE / "main.map").read_text(encoding="utf-8")
    assert "libc.a(libc_stdlib_abs.c.o)" in linker_map
    assert "libc.a(strlen.c.o)" in linker_map
    assert "libc.a(strcmp.S.o)" in linker_map
    assert "mini_lib" not in linker_map
