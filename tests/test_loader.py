"""Check ELF metadata, binary payloads and loading into separate memories."""

import struct

import pytest

from src.config.memory import DmemConfig, ImemConfig
from src.memory.loader import ELFLoader
from src.memory.memory import DMEM_BASE, DataMemory, InstructionMemory


def make_elf(segments=None, entry=16):
    if segments is None:
        segments = [(16, b"\x13\x05\x70\x00", 4, 5), (DMEM_BASE + 8, b"\x07\0\0\0", 8, 6)]
    blob = bytearray(256)
    headers = []
    for address, data, memory_size, flags in segments:
        offset = len(blob)
        headers.append(
            struct.pack("<8I", 1, offset, address, address, len(data), memory_size, flags, 1)
        )
        blob.extend(data)
    header = struct.pack(
        "<16sHHIIIIIHHHHHH",
        b"\x7fELF\x01\x01\x01" + bytes(9),
        2,
        243,
        1,
        entry,
        52,
        0,
        0,
        52,
        32,
        len(headers),
        0,
        0,
        0,
    )
    blob[:52] = header
    blob[52 : 52 + 32 * len(headers)] = b"".join(headers)
    return blob


@pytest.mark.parametrize("source_type", [bytes, str, "path"])
def test_constructor_accepts_bytes_or_path(tmp_path, source_type):
    data = bytes(make_elf())
    path = tmp_path / "program.elf"
    path.write_bytes(data)
    source = data if source_type is bytes else str(path) if source_type is str else path
    loader = ELFLoader(source)
    assert loader.data == data
    assert loader.parse().entry_point == 16


def with_symbols():
    blob = make_elf()
    names = b"\0result\0missing\0"
    name_offset = len(blob)
    blob.extend(names)
    symbol_offset = len(blob)
    blob.extend(bytes(16))
    blob.extend(struct.pack("<IIIBBH", 1, DMEM_BASE + 12, 4, 0x11, 0, 1))
    blob.extend(struct.pack("<IIIBBH", 8, 0, 0, 0x10, 0, 0))
    section_offset = len(blob)
    blob.extend(bytes(40))
    blob.extend(struct.pack("<10I", 0, 3, 0, 0, name_offset, len(names), 0, 0, 1, 0))
    blob.extend(struct.pack("<10I", 0, 2, 0, 0, symbol_offset, 48, 1, 1, 4, 16))
    struct.pack_into("<I", blob, 32, section_offset)
    struct.pack_into("<HH", blob, 46, 40, 3)
    return blob


@pytest.mark.parametrize(("imem_size", "dmem_size"), [(32, 32), (256, 128)])
def test_load_payload_and_zero_bss_without_clearing_other_memory(imem_size, dmem_size):
    loader = ELFLoader(make_elf())
    imem, dmem = (
        InstructionMemory(ImemConfig(size=imem_size)),
        DataMemory(DmemConfig(size=dmem_size, read_latency=3, write_latency=3)),
    )
    dmem.write(DMEM_BASE, b"\xff" * dmem_size, dmem_size, write_byte=True)
    image = loader.load_into(imem, dmem, stack_bytes=0)

    assert image.entry_point == 16 and image.symbols == {}
    assert image.segments[0].data == b"\x13\x05\x70\x00"
    assert image.segments[1].memory_size == 8
    assert imem.peek(16, 4) == 0x00700513
    assert dmem.peek(DMEM_BASE + 8, 4) == 7
    assert dmem.peek(DMEM_BASE + 12, 4) == 0
    assert dmem.peek(DMEM_BASE, 8, read_byte=True) == b"\xff" * 8
    assert dmem.peek(DMEM_BASE + 16, 4) == 0xFFFFFFFF


def test_pure_bss_and_empty_segments():
    loader = ELFLoader(
        make_elf(
            [
                (16, b"\x13\0\0\0", 4, 5),
                (DMEM_BASE, b"", 4, 6),
                (0, b"", 0, 0),
            ]
        )
    )
    imem, dmem = (
        InstructionMemory(ImemConfig(size=32)),
        DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3)),
    )
    dmem.write(DMEM_BASE, 0xFFFFFFFF, 4)
    loader.load_into(imem, dmem, stack_bytes=0)
    assert dmem.peek(DMEM_BASE, 4) == 0


def test_reads_defined_symbols_only():
    image = ELFLoader(with_symbols()).parse()
    assert image.symbols == {"result": DMEM_BASE + 12}


def test_non_load_header_is_ignored():
    blob = make_elf()
    struct.pack_into("<I", blob, 84, 0)
    image = ELFLoader(blob).parse()
    assert len(image.segments) == 1


def test_read_only_data_uses_dmem_and_vaddr():
    blob = make_elf([(16, b"\x13\0\0\0", 4, 5), (DMEM_BASE + 8, b"abc\0", 4, 4)])
    struct.pack_into("<I", blob, 96, 0)  # p_paddr 不取代執行時的 p_vaddr
    loader = ELFLoader(blob)
    imem, dmem = (
        InstructionMemory(ImemConfig(size=32)),
        DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3)),
    )
    loader.load_into(imem, dmem, stack_bytes=0)
    assert dmem.peek(DMEM_BASE + 8, 4, read_byte=True) == b"abc\0"


def test_no_loadable_code_is_rejected():
    with pytest.raises(ValueError, match="entry point"):
        ELFLoader(make_elf([(DMEM_BASE, b"data", 4, 6)])).parse()


@pytest.mark.parametrize(
    ("offset", "format", "value", "message"),
    [
        (0, "I", 0, "magic"),
        (4, "B", 2, "ELF32"),
        (5, "B", 2, "little-endian"),
        (6, "B", 0, "version"),
        (16, "H", 1, "ET_EXEC"),
        (18, "H", 62, "RISC-V"),
        (20, "I", 0, "ET_EXEC"),
        (24, "I", 18, "entry point"),
        (24, "I", 20, "entry point"),
        (24, "I", DMEM_BASE + 8, "entry point"),
        (28, "I", 0, "program header table"),
        (28, "I", 10000, "truncated"),
        (36, "I", 1, "flags"),
        (40, "H", 51, "header size"),
        (42, "H", 31, "header size"),
        (44, "H", 0, "program header table"),
        (44, "H", 0xFFFF, "program header table"),
        (52, "I", 2, "dynamic"),
        (52, "I", 3, "interpreters"),
        (52, "I", 7, "TLS"),
        (56, "I", 10000, "truncated"),
        (72, "I", 3, "segment size"),
        (80, "I", 3, "alignment"),
        (80, "I", 32, "alignment"),
        (92, "I", 0xFFFFFFFE, "segment size"),
        (92, "I", 16, "overlapping"),
        (32, "I", 256, "section header table"),
    ],
)
def test_rejects_invalid_headers(offset, format, value, message):
    blob = make_elf()
    struct.pack_into("<" + format, blob, offset, value)
    with pytest.raises(ValueError):
        ELFLoader(blob).parse()


@pytest.mark.parametrize("length", [0, 4, 51, 70, 263])
def test_rejects_truncated_file(length):
    with pytest.raises(ValueError):
        ELFLoader(make_elf()[:length]).parse()


@pytest.mark.parametrize(
    ("address", "flags", "message"),
    [
        (DMEM_BASE + 30, 6, "DMEM"),
        (0x40000000, 6, "DMEM"),
        (DMEM_BASE, 5, "IMEM"),
        (24, 7, "writable executable"),
    ],
)
def test_invalid_destination_does_not_partially_load(address, flags, message):
    blob = make_elf([(16, b"\x13\0\0\0", 4, 5), (address, b"\x01\x02\x03\x04", 4, flags)])
    loader = ELFLoader(blob)
    imem, dmem = (
        InstructionMemory(ImemConfig(size=32)),
        DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3)),
    )
    imem.write(16, 0xDEADBEEF, 4)
    with pytest.raises(ValueError, match=message):
        loader.load_into(imem, dmem, stack_bytes=0)
    assert imem.peek(16, 4) == 0xDEADBEEF
    assert dmem.peek(DMEM_BASE, 4) == 0


def test_imem_capacity_is_checked():
    with pytest.raises(ValueError, match="IMEM"):
        ELFLoader(make_elf()).load_into(
            InstructionMemory(ImemConfig(size=16)),
            DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3)),
            stack_bytes=0,
        )


@pytest.mark.parametrize("dmem_size", [32, 128])
@pytest.mark.parametrize("data_size", [8, 9])
def test_stack_boundary_includes_bss_and_preserves_memory_on_failure(dmem_size, data_size):
    loader = ELFLoader(
        make_elf(
            [
                (16, b"\x13\0\0\0", 4, 5),
                (DMEM_BASE + 8, b"data", data_size, 6),
            ]
        )
    )
    imem, dmem = (
        InstructionMemory(ImemConfig(size=32)),
        DataMemory(DmemConfig(size=dmem_size, read_latency=3, write_latency=3)),
    )
    imem.write(16, 0xDEADBEEF, 4)
    dmem.write(DMEM_BASE, b"\xff" * dmem_size, dmem_size, write_byte=True)
    if data_size == 8:
        loader.load_into(imem, dmem, stack_bytes=dmem_size - 16)
        assert dmem.peek(DMEM_BASE + 12, 4) == 0
        assert dmem.peek(DMEM_BASE + 16, dmem_size - 16, read_byte=True) == b"\xff" * (
            dmem_size - 16
        )
    else:
        with pytest.raises(ValueError, match="data end=0x80000011, stack bottom=0x80000010"):
            loader.load_into(imem, dmem, stack_bytes=dmem_size - 16)
        assert imem.peek(16, 4) == 0xDEADBEEF
        assert dmem.peek(DMEM_BASE, dmem_size, read_byte=True) == b"\xff" * dmem_size


@pytest.mark.parametrize("flags", [4, 6])
def test_sparse_data_in_stack_is_rejected(flags):
    loader = ELFLoader(
        make_elf(
            [
                (16, b"\x13\0\0\0", 4, 5),
                (DMEM_BASE + 48, b"data", 4, flags),
            ]
        )
    )
    with pytest.raises(ValueError, match="overlaps reserved stacks"):
        loader.load_into(
            InstructionMemory(ImemConfig(size=32)),
            DataMemory(DmemConfig(size=64, read_latency=3, write_latency=3)),
            stack_bytes=32,
        )


@pytest.mark.parametrize("stack_bytes", [32, 33])
def test_stack_capacity_without_data_segments(stack_bytes):
    loader = ELFLoader(make_elf([(16, b"\x13\0\0\0", 4, 5)]))
    imem, dmem = (
        InstructionMemory(ImemConfig(size=32)),
        DataMemory(DmemConfig(size=32, read_latency=3, write_latency=3)),
    )
    if stack_bytes == 32:
        loader.load_into(imem, dmem, stack_bytes=stack_bytes)
        assert imem.peek(16, 4) == 0x13
    else:
        with pytest.raises(ValueError, match="reserved stacks require 33 bytes; DMEM has 32"):
            loader.load_into(imem, dmem, stack_bytes=stack_bytes)
        assert imem.peek(16, 4) == 0


@pytest.mark.parametrize("field,value", [(9, 0), (5, 47), (6, 9), (6, 0)])
def test_rejects_malformed_symbol_table(field, value):
    blob = with_symbols()
    section_offset = struct.unpack_from("<I", blob, 32)[0]
    struct.pack_into("<I", blob, section_offset + 80 + field * 4, value)
    with pytest.raises(ValueError):
        ELFLoader(blob).parse()


def test_rejects_unterminated_symbol_name():
    blob = with_symbols()
    blob[264:280] = b"x" * 16
    with pytest.raises(ValueError):
        ELFLoader(blob).parse()
