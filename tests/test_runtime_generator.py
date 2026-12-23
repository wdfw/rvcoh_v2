"""Generated startup and linker layouts for configurable memory bases."""

import pytest

from src.compiler.runtime_generator import (
    generate_linker,
    generate_startup,
    generate_stdio_port,
)


@pytest.mark.parametrize(
    "imem,dmem,imem_length,dmem_length",
    [
        (0, 0x80000000, 0x80000000, 0x80000000),
        (0x1000, 0x90000000, 0x8FFFF000, 0x70000000),
        (0x80000000, 0x1000, 0x80000000, 0x7FFFF000),
    ],
)
def test_linker_memory_bases(tmp_path, imem, dmem, imem_length, dmem_length):
    path = tmp_path / "generated" / "link.ld"
    assert generate_linker(path.parent, imem_base=imem, dmem_base=dmem) == path
    text = path.read_text(encoding="utf-8")
    assert f"IMEM (rx) : ORIGIN = 0x{imem:08x}, LENGTH = 0x{imem_length:x}" in text
    assert f"DMEM (rw) : ORIGIN = 0x{dmem:08x}, LENGTH = 0x{dmem_length:x}" in text
    assert "ENTRY(_start)" in text and "KEEP(*(.text.start))" in text
    assert text.count("> IMEM") == 1 and text.count("> DMEM") == 3
    assert ".bss (NOLOAD)" in text
    assert b"\r\n" not in path.read_bytes()


@pytest.mark.parametrize("imem,dmem", [(0, 0), (-4, 0x80000000), (2, 0x80000000), (0, 1 << 32)])
def test_invalid_bases_do_not_write(tmp_path, imem, dmem):
    path = tmp_path / "link.ld"
    with pytest.raises(ValueError):
        generate_linker(path.parent, imem_base=imem, dmem_base=dmem)
    assert not path.exists()


def test_startup(tmp_path):
    path = tmp_path / "generated" / "crt0.S"
    assert generate_startup(path.parent) == path
    text = path.read_text(encoding="utf-8")
    assert "call __rvcoh_start" in text and "li a7, 93" in text
    assert text.count("ecall") == 1
    assert b"\r\n" not in path.read_bytes()


def test_stdio_port(tmp_path):
    path = tmp_path / "generated" / "stdio_port.c"
    assert generate_stdio_port(path.parent) == path
    text = path.read_text(encoding="utf-8")
    assert "#include <stdio.h>" in text
    assert 'result __asm__("a0") = 1' in text
    assert 'number __asm__("a7") = 64' in text
    assert "FDEV_SETUP_STREAM(stdout_put, NULL, NULL, _FDEV_SETUP_WRITE)" in text
    assert "FILE *const stdout = &output;" in text
    assert 'number __asm__("a7") = 63' in text
    assert "FILE input = FDEV_SETUP_STREAM(NULL, stdin_get, NULL, _FDEV_SETUP_READ)" in text
    assert "vfscanf(__rvcoh_stdin(), format, args)" in text
    header = (path.parent / "stdio_port.h").read_text(encoding="utf-8")
    assert "#define stdin (__rvcoh_stdin())" in header
    assert "__ASSEMBLER__" in header
    assert b"\r\n" not in path.read_bytes()
    path.write_text("old generated version", encoding="utf-8")
    generate_stdio_port(str(path.parent))
    assert path.read_text(encoding="utf-8") == text
