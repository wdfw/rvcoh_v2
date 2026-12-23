"""Compile C or assemble .s into RV32IMA ELF, map and disassembly.

Format:
    python compile.py <source.c|source.s> <output> <cc> <objdump> [<include> <libc.a>]
        [--imem-base <imem_base>] [--dmem-base <dmem_base>]
        [--linker <link.ld>] [--startup <crt0.S>]
        [--copyright <copyright>]
    Replace <...> with actual paths; [...] is optional.
    Both memory bases are required only when --linker is omitted.

Example (Linux; paths are supplied by the caller):
    python compile.py main.c output /tools/bin/riscv-gcc
        /tools/bin/riscv-objdump /picolibc/include
        /picolibc/lib/rv32im/ilp32/libc.a --imem-base 0x0 --dmem-base 0x80000000
        --copyright /picolibc/copyright
    Join the example lines into one command when executing.
    Positional order: source output cc objdump include libc.
    The source file's parent directory is the DWARF source root.
    Omitted linker/startup files are generated in the output folder on success.
    stdio_port.c is regenerated in the output folder before compilation.
    A .s program supplies its own global _start and uses no C runtime or libc.
"""

import argparse
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from runtime_generator import generate_linker, generate_startup, generate_stdio_port

TIMEOUT_SECONDS = 120
ARTIFACT_SUFFIXES = (".s", ".elf", ".map", ".disasm")


def build(
    source: str | Path,
    output: str | Path,
    *,
    compiler: str,
    objdump: str,
    include: str | Path | None = None,
    libc: str | Path | None = None,
    imem_base: int | None = None,
    dmem_base: int | None = None,
    linker: str | Path | None = None,
    startup: str | Path | None = None,
    copyright_file: str | Path | None = None,
) -> Path:
    """Compile with explicit paths; return the published ELF path."""
    if linker is None and (imem_base is None or dmem_base is None):
        raise ValueError("--imem-base and --dmem-base are required when --linker is omitted")
    source, output = Path(source).resolve(), Path(output).resolve()
    _validate_source(source, output)
    linker = _file(linker) if linker is not None else None
    gcc, objdump = _executable(compiler), _executable(objdump)
    if source.suffix == ".s":
        if startup is not None:
            raise ValueError(".s programs define _start; do not supply --startup")
        return _build_assembly(source, output, gcc, objdump, linker, imem_base, dmem_base)
    if include is None or libc is None:
        raise ValueError("C compilation requires <include> and <libc.a>")
    startup = _file(startup) if startup is not None else None
    libc = _file(libc)
    if copyright_file is not None:
        copyright_file = _file(copyright_file)
    include = _directory(include)
    flags = _flags(include, source.parent)
    stdio_port = generate_stdio_port(output)
    flags.extend(["-include", str(output / "stdio_port.h")])
    with TemporaryDirectory(prefix=".compile-", dir=output) as temporary:
        staging = Path(temporary)
        target = staging / source.name
        if linker is None:
            linker = generate_linker(staging, imem_base=imem_base, dmem_base=dmem_base)
        if startup is None:
            startup = generate_startup(staging)
        _compile(gcc, objdump, source, target, flags, linker, startup, libc, stdio_port)
        _publish(target, output, linker, startup, copyright_file)
    return output / f"{source.stem}.elf"


def main() -> int:
    parser = _parser()
    args = parser.parse_args()
    try:
        elf = build(
            args.source,
            args.output,
            compiler=args.cc,
            objdump=args.objdump,
            include=args.include,
            libc=args.libc,
            imem_base=args.imem_base,
            dmem_base=args.dmem_base,
            linker=args.linker,
            startup=args.startup,
            copyright_file=args.copyright,
        )
    except (OSError, ValueError) as error:
        parser.error(str(error))
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        parser.print_usage()
        parser.exit(1, f"error: {error}\n")
    print(f"ELF: {elf}")
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        usage="%(prog)s <source.c|source.s> <output> <cc> <objdump> [<include> <libc.a>] "
        "[--imem-base <imem_base>] [--dmem-base <dmem_base>] "
        "[--linker <link.ld>] [--startup <crt0.S>] "
        "[--copyright <copyright>]",
    )
    parser.add_argument("source", type=Path, help="input .c or .s file (.s defines _start)")
    parser.add_argument("output", type=Path, help="output folder")
    parser.add_argument("cc", help="RISC-V GCC path or command name")
    parser.add_argument("objdump", help="RISC-V objdump path or command name")
    parser.add_argument("include", type=Path, nargs="?", help="standard C headers; C only")
    parser.add_argument("libc", type=Path, nargs="?", help="RV32IM/ILP32 libc.a; C only")
    parser.add_argument(
        "--imem-base",
        type=lambda value: int(value, 0),
        help="IMEM base; required without --linker",
    )
    parser.add_argument(
        "--dmem-base",
        type=lambda value: int(value, 0),
        help="DMEM base; required without --linker",
    )
    parser.add_argument("--linker", type=Path, help="existing linker script; omit to generate")
    parser.add_argument("--startup", type=Path, help="existing startup assembly; omit to generate")
    parser.add_argument("--copyright", type=Path, help="optional Picolibc license file to copy")
    return parser


def _publish(
    target: Path, output: Path, linker: Path, startup: Path | None, copyright_file: Path | None
) -> None:
    files = [target.with_suffix(suffix) for suffix in ARTIFACT_SUFFIXES]
    files.extend(path for path in (linker, startup) if path and path.parent == target.parent)
    if copyright_file is not None:
        license_path = target.parent / "PICOLIBC_COPYRIGHT"
        shutil.copyfile(copyright_file, license_path)
        files.append(license_path)
    for path in files:
        path.replace(output / path.name)


def _validate_source(source: Path, output: Path) -> None:
    if not (source.suffix.lower() == ".c" or source.suffix == ".s") or not source.is_file():
        raise ValueError(f"expected an existing .c or .s file: {source}")
    if source == (output / "stdio_port.c").resolve():
        raise ValueError("source conflicts with generated output/stdio_port.c")
    if source.suffix == ".s" and source.parent == output:
        raise ValueError("choose a separate build folder for .s source files")


def _file(value: str | Path) -> Path:
    path = Path(value).resolve()
    if not path.is_file():
        raise ValueError(f"file not found: {path}")
    return path


def _directory(value: str | Path) -> Path:
    path = Path(value).resolve()
    if not path.is_dir():
        raise ValueError(f"directory not found: {path}")
    return path


def _executable(value: str) -> str:
    executable = shutil.which(value)
    if executable is None:
        raise ValueError(f"executable not found: {value}")
    return str(Path(executable).resolve())


def _flags(include: Path, source_root: Path) -> list[str]:
    return [
        "-march=rv32ima",
        "-mabi=ilp32",
        "-std=c11",
        "-O0",
        "-g",
        "-gdwarf-4",
        "-fno-builtin",
        "-ffreestanding",
        "-nostdlib",
        "-msmall-data-limit=0",
        "-mno-relax",
        "-ffunction-sections",
        "-fdata-sections",
        "-Wall",
        "-Wextra",
        f"-fdebug-prefix-map={source_root}=.",
        f"-fdebug-prefix-map={source_root.as_posix()}=.",
        "-isystem",
        str(include),
    ]


def _build_assembly(source, output, gcc, objdump, linker, imem_base, dmem_base):
    """Assemble a standalone _start program; publish artifacts only after success."""
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".compile-", dir=output) as temporary:
        target = Path(temporary) / source.name
        if linker is None:
            linker = generate_linker(target.parent, imem_base=imem_base, dmem_base=dmem_base)
        shutil.copyfile(source, target)
        _run(
            [
                gcc,
                "-march=rv32ima",
                "-mabi=ilp32",
                "-g",
                "-gdwarf-4",
                "-nostdlib",
                "-mno-relax",
                f"-Wa,--debug-prefix-map={source.parent}=.",
                f"-Wa,--debug-prefix-map={source.parent.as_posix()}=.",
                "-Wl,--gc-sections",
                "-Wl,--require-defined=_start",
                f"-Wl,-Map={target.with_suffix('.map')}",
                "-T",
                str(linker),
                str(source),
                "-o",
                str(target.with_suffix(".elf")),
            ],
            cwd=source.parent,
        )
        with target.with_suffix(".disasm").open("w", encoding="utf-8", newline="\n") as log:
            _run([objdump, "-d", str(target.with_suffix(".elf"))], stdout=log)
        _publish(target, output, linker, None, None)
    return output / f"{source.stem}.elf"


def _compile(
    gcc: str,
    objdump: str,
    source: Path,
    target: Path,
    flags: list[str],
    linker: Path,
    startup: Path,
    libc: Path,
    stdio_port: Path,
) -> None:
    _run([gcc, *flags, "-S", str(source), "-o", str(target.with_suffix(".s"))], cwd=source.parent)
    _run(
        [
            gcc,
            *flags,
            "-Wl,--gc-sections",
            f"-Wl,-Map={target.with_suffix('.map')}",
            "-T",
            str(linker),
            str(startup),
            str(target.with_suffix(".s")),
            str(stdio_port),
            str(libc),
            "-lgcc",
            "-o",
            str(target.with_suffix(".elf")),
        ],
        cwd=source.parent,
    )
    with target.with_suffix(".disasm").open("w", encoding="utf-8", newline="\n") as output:
        _run([objdump, "-d", str(target.with_suffix(".elf"))], stdout=output)


def _run(command: list[str], **kwargs) -> None:
    print(subprocess.list2cmdline(command), flush=True)
    subprocess.run(command, check=True, timeout=TIMEOUT_SECONDS, **kwargs)


if __name__ == "__main__":
    raise SystemExit(main())
