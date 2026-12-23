"""Assemble standalone .s, preserve source lines, and run per-Hart ECALL I/O."""

import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System
from src.ui.toolchain import source_root

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "example/asm_input"


@pytest.fixture(scope="module")
def assembly_elf(tmp_path_factory):
    gcc = shutil.which("riscv64-unknown-elf-gcc")
    objdump = shutil.which("riscv64-unknown-elf-objdump")
    if not gcc or not objdump:
        pytest.skip("RISC-V GCC and objdump required")
    output = tmp_path_factory.mktemp("assembly-build")
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "src/compiler/compile.py"),
            str(CASE / "main.s"),
            str(output),
            gcc,
            objdump,
            "--imem-base",
            "0",
            "--dmem-base",
            "0x80000000",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return output / "main.elf"


@pytest.mark.parametrize("mode", ["No cache", "Cache", "MSI", "MESI", "MOESI"])
def test_assembly_input_output_all_harts_and_source_mapping(assembly_elf, mode):
    config = load_config(CASE / "config.yaml")
    config = replace(
        config,
        system=replace(
            config.system,
            keeping_event=0,
            use_cache=mode != "No cache",
            protocol="NONE" if mode in ("No cache", "Cache") else mode,
        ),
    )
    system = System(config, ELFLoader(assembly_elf))
    assert system.image.entry_point == system.image.symbols["_start"]
    assert "__rvcoh_start" not in system.image.symbols
    assert system.image.source_at(system.image.entry_point).path.endswith("main.s")
    if assembly_elf.parent == CASE / "build":
        source = system.image.source_at(system.image.entry_point)
        assert (source_root(assembly_elf, system.image) / source.path).read_bytes() == (
            CASE / "main.s"
        ).read_bytes()
    system.run(100)
    assert all(system.console.waiting_for_input.values())
    assert len(system.console.waiting_for_input) == 4
    for hart in (2, 0, 3, 1):
        system.console.queue_input(hart, f"hart-{hart}\n".encode())
    system.run(5000)
    assert system.finished and not system.failed
    for hart in range(4):
        assert [data for owner, data in system.console.output_lines if owner == hart] == [
            f"Enter text: hart-{hart}".encode()
        ]
    system.reset()
    assert not system.console.output_lines and not system.console.input_buffers
