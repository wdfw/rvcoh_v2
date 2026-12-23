"""Explicit compiler inputs, subprocess entry point and usage errors."""

import importlib
import subprocess
import sys
from pathlib import Path

import pytest

with pytest.MonkeyPatch.context() as import_path:
    import_path.syspath_prepend(str(Path(__file__).resolve().parents[1] / "src/compiler"))
    compiler = importlib.import_module("compile")


@pytest.fixture
def inputs(tmp_path):
    source = tmp_path / "hello.world.c"
    source.write_text("int main(void) { return 0; }", encoding="utf-8")
    options = dict(
        compiler=sys.executable,
        objdump=sys.executable,
        include=tmp_path,
        imem_base=0x1000,
        dmem_base=0x90000000,
    )
    for name in ("linker", "startup", "libc", "copyright_file"):
        path = tmp_path / name
        path.write_text("test input", encoding="utf-8")
        options[name] = path
    return source, tmp_path / "output folder", options


@pytest.fixture
def calls(monkeypatch):
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if "-T" in command and "-Wl,--require-defined=_start" not in command:
            ports = [Path(arg) for arg in command if arg.endswith("stdio_port.c")]
            assert len(ports) == 1 and ports[0].is_file()
        if "stdout" in kwargs:
            kwargs["stdout"].write("disassembly")
        if "-o" in command:
            Path(command[command.index("-o") + 1]).write_text("generated", encoding="utf-8")
        for arg in command:
            if arg.startswith("-Wl,-Map="):
                Path(arg.removeprefix("-Wl,-Map=")).write_text("map", encoding="utf-8")

    monkeypatch.setattr(compiler, "_run", run)
    return commands


def test_build_explicit_paths(inputs, calls):
    source, output, options = inputs
    elf = compiler.build(source, output, **options)
    assert elf == output / "hello.world.elf"
    assert sorted(p.name for p in output.iterdir()) == sorted(
        [f"hello.world{suffix}" for suffix in compiler.ARTIFACT_SUFFIXES]
        + ["PICOLIBC_COPYRIGHT", "stdio_port.c", "stdio_port.h"]
    )
    assert str(source) in calls[0]
    assert calls[0][calls[0].index("-isystem") + 1] == str(options["include"])
    assert calls[1][calls[1].index("-T") + 1] == str(options["linker"])
    assert str(options["startup"]) in calls[1] and str(options["libc"]) in calls[1]
    assert str(output / "stdio_port.c") in calls[1]
    assert f"-fdebug-prefix-map={source.parent}=." in calls[0]
    assert calls[2][0] == str(Path(sys.executable).resolve())


def test_failed_build_preserves_outputs(inputs, calls, monkeypatch):
    source, output, options = inputs
    elf = compiler.build(source, output, **options)
    note = output / "notes.txt"
    note.write_text("keep", encoding="utf-8")

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gcc")

    monkeypatch.setattr(compiler, "_run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        compiler.build(source, output, **options)
    assert elf.read_text(encoding="utf-8") == "generated"
    assert note.read_text(encoding="utf-8") == "keep"
    assert not list(output.glob(".compile-*"))


@pytest.mark.parametrize("field", ["linker", "startup", "libc", "copyright_file", "include"])
def test_missing_input_path(inputs, field):
    source, output, options = inputs
    options[field] = source.parent / "missing"
    with pytest.raises(ValueError, match="not found"):
        compiler.build(source, output, **options)
    assert not output.exists()


def test_missing_tool(inputs):
    source, output, options = inputs
    options["compiler"] = "missing-riscv-compiler"
    with pytest.raises(ValueError, match="executable not found"):
        compiler.build(source, output, **options)
    assert not output.exists()


def test_invalid_source(inputs):
    source, output, options = inputs
    with pytest.raises(ValueError, match="existing .c"):
        compiler.build(source.with_suffix(".txt"), output, **options)


def test_source_cannot_be_generated_stdio_port(inputs, calls):
    source, _, options = inputs
    source = source.rename(source.parent / "stdio_port.c")
    content = source.read_bytes()
    with pytest.raises(ValueError, match="source conflicts"):
        compiler.build(source, source.parent, **options)
    assert source.read_bytes() == content
    assert calls == []


@pytest.mark.parametrize("arguments,code", [(["--help"], 0), ([], 2), (["input.c", "out"], 2)])
def test_cli_usage_from_other_directory(tmp_path, arguments, code):
    result = subprocess.run(
        [sys.executable, "-B", str(Path(compiler.__file__).resolve()), *arguments],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == code
    text = result.stdout + result.stderr
    assert "usage:" in text and "linker" in text and "libc" in text
    assert "<source.c|source.s> <output>" in text and "[--copyright <copyright>]" in text
    assert "[--linker <link.ld>]" in text and "--libc" not in text
    assert "[--imem-base <imem_base>]" in text and "[--dmem-base <dmem_base>]" in text
    assert "source_root" not in text


def test_cli_bad_paths_prints_usage(inputs, monkeypatch, capsys):
    source, output, options = inputs
    args = ["compile.py", str(source), str(output)]
    for key in ("compiler", "objdump", "include", "libc"):
        args.append(str(options[key]))
    args.extend(
        ["--imem-base", str(options["imem_base"]), "--dmem-base", str(options["dmem_base"])]
    )
    args[1] = str(source.with_suffix(".missing"))
    monkeypatch.setattr(sys, "argv", args)
    with pytest.raises(SystemExit) as error:
        compiler.main()
    assert error.value.code == 2
    text = capsys.readouterr().err
    assert "usage:" in text and "existing .c" in text


@pytest.mark.parametrize("with_copyright", [False, True])
def test_cli_positional_arguments(inputs, calls, monkeypatch, with_copyright):
    source, output, options = inputs
    args = ["compile.py", str(source), str(output)]
    for key in ("compiler", "objdump", "include", "libc"):
        args.append(str(options[key]))
    args.extend(
        ["--imem-base", str(options["imem_base"]), "--dmem-base", str(options["dmem_base"])]
    )
    if with_copyright:
        args.extend(["--copyright", str(options["copyright_file"])])
    monkeypatch.setattr(sys, "argv", args)
    assert compiler.main() == 0
    assert (output / "hello.world.elf").is_file()
    assert (output / "link.ld").is_file() and (output / "crt0.S").is_file()
    assert (output / "PICOLIBC_COPYRIGHT").exists() == with_copyright


def test_build_without_copyright(inputs, calls):
    source, output, options = inputs
    del options["copyright_file"]
    assert compiler.build(source, output, **options).is_file()
    assert not (output / "PICOLIBC_COPYRIGHT").exists()


def test_gcc_uses_source_directory(inputs, calls, monkeypatch):
    source, output, options = inputs
    nested = source.parent / "nested case"
    nested.mkdir()
    source = source.rename(nested / source.name)
    working_directories = []
    run = compiler._run

    def record(command, **kwargs):
        if "-o" in command:
            working_directories.append(kwargs["cwd"])
        run(command, **kwargs)

    monkeypatch.setattr(compiler, "_run", record)
    compiler.build(source, output, **options)
    assert working_directories == [source.parent, source.parent]
    assert f"-fdebug-prefix-map={source.parent}=." in calls[0]


@pytest.mark.parametrize(
    "use_linker,use_startup", [(False, False), (False, True), (True, False), (True, True)]
)
def test_optional_runtime_files(inputs, calls, use_linker, use_startup):
    source, output, options = inputs
    for name, supplied in (("linker", use_linker), ("startup", use_startup)):
        if not supplied:
            del options[name]
    compiler.build(source, output, **options)
    assert (output / "link.ld").exists() == (not use_linker)
    assert (output / "crt0.S").exists() == (not use_startup)
    assert str(output / "stdio_port.c") in calls[1]
    if not use_linker:
        content = (output / "link.ld").read_text(encoding="utf-8")
        assert "ORIGIN = 0x00001000" in content and "ORIGIN = 0x90000000" in content
    else:
        assert calls[1][calls[1].index("-T") + 1] == str(options["linker"])


def test_generation_failure_keeps_old_files(inputs, monkeypatch):
    source, output, options = inputs
    del options["linker"], options["startup"]
    output.mkdir()
    for name in ("link.ld", "crt0.S", "hello.world.elf"):
        (output / name).write_text("old", encoding="utf-8")

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "gcc")

    monkeypatch.setattr(compiler, "_run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        compiler.build(source, output, **options)
    for name in ("link.ld", "crt0.S", "hello.world.elf"):
        assert (output / name).read_text(encoding="utf-8") == "old"
    assert (output / "stdio_port.c").is_file()
    assert not list(output.glob(".compile-*"))


def test_cli_hex_addresses(inputs, calls, monkeypatch):
    source, output, options = inputs
    args = ["compile.py", str(source), str(output)]
    args.extend(str(options[key]) for key in ("compiler", "objdump", "include", "libc"))
    args.extend(
        ["--dmem-base", "0xa0000000", "--imem-base", "0x2000", "--startup", str(options["startup"])]
    )
    monkeypatch.setattr(sys, "argv", args)
    assert compiler.main() == 0
    content = (output / "link.ld").read_text(encoding="utf-8")
    assert "ORIGIN = 0x00002000" in content and "ORIGIN = 0xa0000000" in content
    assert str(options["startup"]) in calls[1]


def test_linker_without_bases(inputs, calls, monkeypatch):
    source, output, options = inputs
    del options["imem_base"], options["dmem_base"]
    compiler.build(source, output, **options)
    args = ["compile.py", str(source), str(output)]
    args.extend(str(options[key]) for key in ("compiler", "objdump", "include", "libc"))
    args.extend(["--linker", str(options["linker"])])
    monkeypatch.setattr(sys, "argv", args)
    assert compiler.main() == 0
    assert (output / "crt0.S").is_file()
    assert not (output / "link.ld").exists()


@pytest.mark.parametrize("bases", [[], ["--imem-base", "0x0"], ["--dmem-base", "0x90000000"]])
def test_cli_requires_both_bases_without_linker(inputs, monkeypatch, capsys, bases):
    source, output, options = inputs
    args = ["compile.py", str(source), str(output)]
    args.extend(str(options[key]) for key in ("compiler", "objdump", "include", "libc"))
    monkeypatch.setattr(sys, "argv", args + bases)
    with pytest.raises(SystemExit) as error:
        compiler.main()
    assert error.value.code == 2
    text = capsys.readouterr().err
    assert "usage:" in text and "required when --linker is omitted" in text
    assert not output.exists()


def test_assembly_build_has_no_c_dependencies(inputs, calls):
    source, output, options = inputs
    source = source.with_suffix(".s")
    source.write_text(".globl _start\n_start:\n  nop\n", encoding="utf-8")
    options.pop("startup")
    options.pop("linker")
    for key in ("include", "libc", "copyright_file"):
        options[key] = source.parent / "not-needed"
    assert compiler.build(source, output, **options) == output / "hello.world.elf"
    assert (output / source.name).read_bytes() == source.read_bytes()
    assert sorted(path.name for path in output.iterdir()) == sorted(
        [f"hello.world{suffix}" for suffix in compiler.ARTIFACT_SUFFIXES] + ["link.ld"]
    )
    assert len(calls) == 2
    assert str(source) in calls[0]
    assert "-Wl,--require-defined=_start" in calls[0]
    assert "-S" not in calls[0] and "-include" not in calls[0]
    assert not any("libc" in arg or "stdio_port" in arg for arg in calls[0])


def test_assembly_cli_needs_only_tools_and_memory_bases(inputs, calls, monkeypatch):
    source, output, options = inputs
    source = source.with_suffix(".s")
    source.write_text(".globl _start\n_start: nop\n", encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "compile.py",
            str(source),
            str(output),
            options["compiler"],
            options["objdump"],
            "--imem-base",
            "0",
            "--dmem-base",
            "0x80000000",
        ],
    )
    assert compiler.main() == 0
    assert (output / "hello.world.elf").is_file()
    assert not (output / "crt0.S").exists()


@pytest.mark.parametrize("suffix", [".S", ".asm"])
def test_only_lowercase_s_assembly_is_accepted(inputs, suffix):
    source, output, options = inputs
    source = source.with_suffix(suffix)
    source.write_text(".globl _start\n_start: nop\n", encoding="utf-8")
    with pytest.raises(ValueError, match="existing .c or .s"):
        compiler.build(source, output, **options)


def test_assembly_failure_preserves_source_and_previous_artifacts(inputs, calls, monkeypatch):
    source, output, options = inputs
    source = source.with_suffix(".s")
    source.write_text(".globl _start\n_start: nop\n", encoding="utf-8")
    options.pop("startup")
    compiler.build(source, output, **options)
    before = {path.name: path.read_bytes() for path in output.iterdir()}

    def fail(*args, **kwargs):
        raise subprocess.CalledProcessError(1, "assembler")

    monkeypatch.setattr(compiler, "_run", fail)
    with pytest.raises(subprocess.CalledProcessError):
        compiler.build(source, output, **options)
    assert before == {path.name: path.read_bytes() for path in output.iterdir()}
    assert source.read_text() == ".globl _start\n_start: nop\n"
    with pytest.raises(ValueError, match="separate build folder"):
        compiler.build(source, source.parent, **options)


def test_c_still_requires_standard_library(inputs):
    source, output, options = inputs
    options.pop("include")
    options.pop("libc")
    with pytest.raises(ValueError, match="C compilation requires"):
        compiler.build(source, output, **options)
