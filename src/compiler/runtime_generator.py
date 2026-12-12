"""Generate the linker layout, Hart startup and Picolibc stdout device."""

from pathlib import Path

ADDRESS_LIMIT = 1 << 32

SECTIONS = """SECTIONS
{
    .text : {
        KEEP(*(.text.start))
        *(.text .text.*)
    } > IMEM

    .rodata : {
        *(.rodata .rodata.* .srodata .srodata.*)
    } > DMEM

    .data : {
        *(.data .data.* .sdata .sdata.*)
    } > DMEM

    .bss (NOLOAD) : {
        *(.bss .bss.* .sbss .sbss.* COMMON)
    } > DMEM

    _end = .;

    /DISCARD/ : {
        *(.comment)
        *(.note .note.*)
        *(.eh_frame .eh_frame_hdr)
        *(.riscv.attributes)
    }
}
"""

STARTUP = """# System initializes pc, sp, a0 (hartid), and a1 (num_cores).
# The ELF loader initializes data and clears BSS.
    .section .text.start
    .global _start
_start:
    call main
    li a7, 93          # Exit with main's return value in a0.
    ecall
1:  j 1b
"""

STDIO_PORT = """/* Picolibc stdout device: forward each byte to the existing ECALL write. */
#include <stdio.h>

static int stdout_put(char character, FILE *stream)
{
    (void)stream;
    register int result __asm__("a0") = 1;
    register const char *buffer __asm__("a1") = &character;
    register unsigned size __asm__("a2") = 1;
    register unsigned number __asm__("a7") = 64;
    __asm__ volatile("ecall"
                     : "+r"(result)
                     : "r"(buffer), "r"(size), "r"(number)
                     : "memory");
    return result == 1 ? 0 : _FDEV_ERR;
}

static FILE output = FDEV_SETUP_STREAM(stdout_put, NULL, NULL, _FDEV_SETUP_WRITE);
FILE *const stdout = &output;
"""


def generate_linker(
    folder: str | Path,
    *,
    imem_base: int,
    dmem_base: int,
) -> Path:
    """Write link.ld; LENGTH is an address-space bound, not physical capacity."""
    for base in (imem_base, dmem_base):
        if not 0 <= base < ADDRESS_LIMIT or base % 4:
            raise ValueError("memory base must be a word-aligned RV32 address")
    if imem_base == dmem_base:
        raise ValueError("IMEM and DMEM bases must differ")
    imem_end = dmem_base if dmem_base > imem_base else ADDRESS_LIMIT
    dmem_end = imem_base if imem_base > dmem_base else ADDRESS_LIMIT
    header = f"""/* Physical capacities are checked by the ELF loader. */
OUTPUT_ARCH("riscv")
ENTRY(_start)

MEMORY
{{
    IMEM (rx) : ORIGIN = 0x{imem_base:08x}, LENGTH = 0x{imem_end - imem_base:x}
    DMEM (rw) : ORIGIN = 0x{dmem_base:08x}, LENGTH = 0x{dmem_end - dmem_base:x}
}}

"""
    return _write(Path(folder) / "link.ld", header + SECTIONS)


def generate_startup(folder: str | Path) -> Path:
    """Write startup code for the existing main/exit calling convention."""
    return _write(Path(folder) / "crt0.S", STARTUP)


def generate_stdio_port(folder: str | Path) -> Path:
    """Write the stdout-only Picolibc device to stdio_port.c."""
    return _write(Path(folder) / "stdio_port.c", STDIO_PORT)


def _write(path: str | Path, content: str) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return path
