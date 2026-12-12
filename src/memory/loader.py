"""ELF parsing, validation and initial program image loading."""

from io import BytesIO
from pathlib import Path

from elftools.common.exceptions import ELFError
from elftools.elf.constants import P_FLAGS
from elftools.elf.elffile import ELFFile

from src.config import DISPLAY_CONFIG
from src.config.hart import INSTRUCTION_SIZE, WORD_MASK
from src.core.elf import ELFImage, ELFSegment
from src.memory.memory import DataMemory, InstructionMemory
from src.memory.source_lines import read_source_ranges


class ELFLoader:
    """Use pyelftools to read static little-endian RV32 executable images."""

    def __init__(self, source: bytes | str | Path):
        if isinstance(source, (str, Path)) :
            self.data = Path(source).read_bytes()
        else :
            self.data = source

    def parse(self) -> ELFImage:
        """Extract an independent image without changing emulator memory."""
        try:
            elf = ELFFile(BytesIO(self.data))
            self._validate_header(elf)
            segments = self._read_segments(elf)
            self._validate_segments(elf["e_entry"], segments)
            return ELFImage(
                elf["e_entry"], segments, self._read_symbols(elf), read_source_ranges(elf)
            )
        except ELFError as error:
            raise ValueError(f"invalid ELF: {error}") from error

    def load_into(self, imem: InstructionMemory, dmem: DataMemory, *, stack_bytes: int) -> ELFImage:
        """Parse and load the program, returning its metadata and segment bytes."""
        image = self.parse()
        self._validate_memory(image, imem, dmem)
        self._validate_stack(image, dmem, stack_bytes)
        for segment in image.segments:
            if segment.memory_size:
                memory = imem if segment.flags & P_FLAGS.PF_X else dmem
                payload = segment.data + bytes(segment.memory_size - len(segment.data))
                memory.write(segment.address, payload, segment.memory_size, write_byte=True)
        return image

    def _validate_header(self, elf: ELFFile) -> None:
        if elf.elfclass != 32 or not elf.little_endian:
            raise ValueError("expected ELF32 little-endian")
        if elf["e_type"] != "ET_EXEC" or elf["e_machine"] != "EM_RISCV":
            raise ValueError("expected a RISC-V executable ELF (ET_EXEC)")
        if elf["e_ident"]["EI_VERSION"] != "EV_CURRENT" or elf["e_version"] != "EV_CURRENT":
            raise ValueError("unsupported ELF version")
        if elf["e_flags"] != 0:
            raise ValueError("unsupported RISC-V ELF flags; expected ILP32 without RVC")
        if elf["e_ehsize"] != elf.structs.Elf_Ehdr.sizeof():
            raise ValueError("invalid ELF header size")
        if elf["e_phentsize"] != elf.structs.Elf_Phdr.sizeof():
            raise ValueError("invalid ELF program header size")
        if elf["e_phoff"] < elf["e_ehsize"] or not 0 < elf["e_phnum"] < 0xFFFF:
            raise ValueError("missing or unsupported ELF program header table")
        self._validate_file_range(elf["e_phoff"], elf["e_phnum"] * elf["e_phentsize"])
        if elf["e_shoff"] or elf["e_shnum"]:
            if not elf["e_shnum"] or elf["e_shentsize"] != elf.structs.Elf_Shdr.sizeof():
                raise ValueError("invalid or unsupported ELF section header table")
            self._validate_file_range(elf["e_shoff"], elf["e_shnum"] * elf["e_shentsize"])

    def _read_segments(self, elf: ELFFile) -> tuple[ELFSegment, ...]:
        segments = []
        for segment in elf.iter_segments():
            if segment["p_type"] in ("PT_DYNAMIC", "PT_INTERP", "PT_TLS"):
                raise ValueError("dynamic linking, interpreters and TLS are not supported")
            if segment["p_type"] != "PT_LOAD":
                continue
            address, size = segment["p_vaddr"], segment["p_memsz"]
            file_size, offset = segment["p_filesz"], segment["p_offset"]
            if file_size > size or address + size > WORD_MASK + 1:
                raise ValueError("invalid ELF segment size")
            align = segment["p_align"]
            if align > 1 and (align & (align - 1) or address % align != offset % align):
                raise ValueError("invalid ELF segment alignment")
            self._validate_file_range(offset, file_size)
            segments.append(ELFSegment(address, size, segment["p_flags"], segment.data()))
        return tuple(segments)

    def _validate_segments(self, entry: int, segments: tuple[ELFSegment, ...]) -> None:
        occupied = sorted((s for s in segments if s.memory_size), key=lambda s: s.address)
        for previous, current in zip(occupied, occupied[1:], strict=False):
            if previous.end_address > current.address:
                raise ValueError("overlapping ELF load segments")
        if entry % INSTRUCTION_SIZE or not any(
            s.flags & P_FLAGS.PF_X
            and s.address <= entry
            and entry + INSTRUCTION_SIZE <= s.address + len(s.data)
            for s in segments
        ):
            raise ValueError("ELF entry point must reference an aligned executable instruction")

    def _read_symbols(self, elf: ELFFile) -> dict[str, int]:
        symbols = {}
        for section in elf.iter_sections():
            if section["sh_type"] != "SHT_SYMTAB":
                continue
            if section["sh_size"] % section["sh_entsize"]:
                raise ValueError("invalid ELF symbol table size")
            self._validate_file_range(section["sh_offset"], section["sh_size"])
            strings = section.stringtable
            self._validate_file_range(strings["sh_offset"], strings["sh_size"])
            names = strings.data()
            for symbol in section.iter_symbols():
                if names.find(b"\0", symbol["st_name"]) < 0:
                    raise ValueError("invalid ELF symbol name")
                if symbol["st_shndx"] == "SHN_UNDEF" or not symbol.name:
                    continue
                if symbol["st_info"]["type"] in ("STT_SECTION", "STT_FILE"):
                    continue
                if symbol["st_info"]["bind"] != "STB_LOCAL" or symbol.name not in symbols:
                    symbols[symbol.name] = symbol["st_value"]
        return symbols

    def _validate_file_range(self, offset: int, size: int) -> None:
        if offset + size > len(self.data):
            position = DISPLAY_CONFIG.format_address(offset)
            raise ValueError(f"truncated ELF data at file offset {position}")

    def _validate_memory(self, image: ELFImage, imem: InstructionMemory, dmem: DataMemory) -> None:
        for segment in image.segments:
            if not segment.memory_size:
                continue
            executable = segment.flags & P_FLAGS.PF_X
            memory = imem if executable else dmem
            base = memory.end_address - len(memory)
            if not base <= segment.address < segment.end_address <= memory.end_address:
                name = "IMEM" if executable else "DMEM"
                address = DISPLAY_CONFIG.format_address(segment.address)
                raise ValueError(f"ELF segment outside {name}: {address}")
            if executable and segment.flags & P_FLAGS.PF_W:
                raise ValueError("writable executable ELF segments are not supported")

    def _validate_stack(self, image: ELFImage, dmem: DataMemory, stack_bytes: int) -> None:
        if not 0 <= stack_bytes <= len(dmem):
            raise ValueError(f"reserved stacks require {stack_bytes} bytes; DMEM has {len(dmem)}")
        bottom = dmem.end_address - stack_bytes
        for segment in image.segments:
            if segment.memory_size and not segment.flags & P_FLAGS.PF_X:
                if segment.end_address > bottom:
                    end = DISPLAY_CONFIG.format_address(segment.end_address)
                    start = DISPLAY_CONFIG.format_address(bottom)
                    raise ValueError(
                        f"ELF data overlaps reserved stacks: data end={end}, stack bottom={start}"
                    )
