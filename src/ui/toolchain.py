"""Invoke the user's compiler CLI and validate the ELF with the current config."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.memory.loader import ELFLoader
from src.system import System

COMPILER_SCRIPT = Path(__file__).resolve().parents[1] / "compiler/compile.py"


@dataclass(frozen=True)
class CompileResult:
    ok: bool
    elf: Path | None
    source_root: Path
    log: str


def compiler_command(source: Path, output: Path, config, settings: dict) -> list[str]:
    for key in ("python", "cc", "objdump", "include", "libc"):
        if not settings.get(key, "").strip():
            raise ValueError(f"compiler field required: {key}")
    command = [
        settings["python"],
        "-B",
        str(COMPILER_SCRIPT),
        str(source),
        str(output),
        settings["cc"],
        settings["objdump"],
        settings["include"],
        settings["libc"],
    ]
    if not settings.get("linker", "").strip():
        command += [
            "--imem-base",
            hex(config.imem.base_address),
            "--dmem-base",
            hex(config.dmem.base_address),
        ]
    for key in ("linker", "startup", "copyright"):
        if settings.get(key, "").strip():
            command += [f"--{key}", settings[key]]
    return command


def build_program(program: str, output_folder: str, config, settings: dict) -> CompileResult:
    source = Path(program).resolve()
    log = ""
    try:
        config.validate()
        if not output_folder.strip():
            raise ValueError("output folder is required")
        if not source.is_file() or source.suffix.lower() not in (".c", ".elf"):
            raise ValueError("choose an existing .c or .elf file")
        output = Path(output_folder).resolve()
        if source.suffix.lower() == ".c":
            command = compiler_command(source, output, config, settings)
            log = "$ " + subprocess.list2cmdline(command) + "\n"
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=390,
            )
            log += result.stdout + result.stderr
            if result.returncode:
                return CompileResult(
                    False, None, source.parent, log + f"Compiler exit {result.returncode}\n"
                )
            elf = output / f"{source.stem}.elf"
        else:
            elf = source
            log = f"Using ELF: {elf}\n"
        system = System(config, ELFLoader(elf))
        root = source.parent if source.suffix.lower() == ".c" else source_root(elf, system.image)
        return CompileResult(True, elf, root, log + f"Validated ELF: {elf}\n")
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as error:
        return CompileResult(False, None, source.parent, log + f"error: {error}\n")


def source_root(elf: Path, image) -> Path:
    for root in (*elf.resolve().parents, Path(__file__).resolve().parents[2]):
        if any(
            row.path.endswith(".c") and (root / row.path).is_file() for row in image.source_ranges
        ):
            return root
    return elf.parent
