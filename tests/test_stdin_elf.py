"""Compile and execute real Picolibc stdin calls with independent Hart FILE state."""

import shutil
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from src.config import load_config
from src.memory.loader import ELFLoader
from src.system import System

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def input_elf(tmp_path_factory):
    gcc = shutil.which("riscv64-unknown-elf-gcc")
    objdump = shutil.which("riscv64-unknown-elf-objdump")
    libc_root = ROOT / ".toolchains/picolibc/usr/lib/picolibc/riscv64-unknown-elf"
    if not gcc or not objdump or not libc_root.is_dir():
        pytest.skip("RISC-V GCC and local Picolibc required")
    output = tmp_path_factory.mktemp("stdin-build")
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "src/compiler/compile.py"),
            str(ROOT / "example/input/main.c"),
            str(output),
            gcc,
            objdump,
            str(libc_root / "include"),
            str(libc_root / "lib/rv32im/ilp32/libc.a"),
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
def test_standard_c_input_is_isolated_in_every_memory_mode(input_elf, mode):
    config = load_config(ROOT / "example/input/config.yaml")
    config = replace(
        config,
        system=replace(
            config.system,
            keeping_event=0,
            use_cache=mode != "No cache",
            protocol="NONE" if mode in ("No cache", "Cache") else mode,
        ),
    )
    system = System(config, ELFLoader(input_elf))
    counts = dict.fromkeys(range(4), 0)
    targets = []
    for _ in range(250000):
        system.step()
        # Fill the queue together first, then select a waiting Hart.
        waiting = sorted(hart for hart, state in system.console.waiting_for_input.items() if state)
        if not targets and len(waiting) != 4:
            continue
        target = next(iter(waiting), None)
        if target is not None:
            targets.append(target)
            if target == 0:
                system.console.close_input(target)
            else:
                message = f"{100 + target}\n" if counts[target] == 0 else f"name-{target}\n"
                system.console.queue_input(target, message.encode())
            counts[target] += 1
        if system.finished:
            break
    assert system.finished and not system.failed
    assert counts == {0: 1, 1: 2, 2: 2, 3: 2}
    assert len(set(targets[:4])) == 4
    for hart in range(4):
        text = b"\n".join(data for owner, data in system.console.output_lines if owner == hart)
        expected = (
            b"No number received."
            if hart == 0
            else f"number={100 + hart}, name=name-{hart}".encode()
        )
        assert expected in text
    assert len({hart.read_reg(4) for hart in system.harts}) == 4  # distinct FILE pointers
    system.reset()
    assert not system.console.input_buffers and not system.console.input_closed_harts
