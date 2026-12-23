"""Invoke the user's compiler CLI and validate the ELF with the current config."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from src.memory.loader import ELFLoader
from src.system import System

COMPILER_SCRIPT = Path(__file__).resolve().parents[1] / "compiler/compile.py"


def is_source_file(path: Path) -> bool:
    return path.suffix.lower() == ".c" or path.suffix == ".s"


@dataclass(frozen=True)
class CompileResult:
    ok: bool
    elf: Path | None
    source_root: Path
    log: str


def compiler_command(source: Path, output: Path, config, settings: dict) -> list[str]:
    is_assembly = source.suffix == ".s"
    required = (
        ("python", "cc", "objdump")
        if is_assembly
        else ("python", "cc", "objdump", "include", "libc")
    )
    for key in required:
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
    ]
    if not is_assembly:
        command += [settings["include"], settings["libc"]]
    command += [
        "--imem-base",
        hex(config.imem.base_address),
        "--dmem-base",
        hex(config.dmem.base_address),
    ]
    if not is_assembly and settings.get("copyright", "").strip():
        command += ["--copyright", settings["copyright"]]
    return command


def build_program(
    program: str, output_folder: str, config, settings: dict, runner=None
) -> CompileResult:
    source = Path(program).resolve()
    log = ""
    try:
        config.validate()
        if not output_folder.strip():
            raise ValueError("output folder is required")
        if not source.is_file() or not (is_source_file(source) or source.suffix.lower() == ".elf"):
            raise ValueError("choose an existing .c, .s or .elf file")
        output = Path(output_folder).resolve()
        if is_source_file(source):
            command = compiler_command(source, output, config, settings)
            log = "$ " + subprocess.list2cmdline(command) + "\n"
            result = (runner or subprocess.run)(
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
        root = source.parent if is_source_file(source) else source_root(elf, system.image)
        return CompileResult(True, elf, root, log + f"Validated ELF: {elf}\n")
    except (OSError, ValueError, TypeError, subprocess.TimeoutExpired) as error:
        return CompileResult(False, None, source.parent, log + f"error: {error}\n")


def source_root(elf: Path, image) -> Path:
    for root in (*elf.resolve().parents, Path(__file__).resolve().parents[2]):
        if any(
            is_source_file(Path(row.path)) and (root / row.path).is_file()
            for row in image.source_ranges
        ):
            return root
    return elf.parent
