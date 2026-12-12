"""Read DWARF source locations as instruction address ranges for the loader."""

from pathlib import PurePosixPath

from src.core.elf import SourceRange


def read_source_ranges(elf) -> tuple[SourceRange, ...]:
    if not elf.has_dwarf_info(strict=True):
        return ()
    dwarf = elf.get_dwarf_info()
    ranges = []
    for unit in dwarf.iter_CUs():
        program = dwarf.line_program_for_CU(unit)
        if program is None:
            continue
        directory = unit.get_top_DIE().attributes.get("DW_AT_comp_dir")
        compilation_dir = directory.value.decode("utf-8", errors="replace") if directory else ""
        ranges.extend(_program_ranges(program, compilation_dir))
    return tuple(sorted(ranges, key=lambda source: source.start_address))


def _program_ranges(program, compilation_dir: str) -> list[SourceRange]:
    ranges = []
    previous = None
    for entry in program.get_entries():
        state = entry.state
        if state is None:
            continue
        if previous is not None and previous.line and previous.address < state.address:
            path = _source_path(program.header, previous.file, compilation_dir)
            ranges.append(SourceRange(previous.address, state.address, path, previous.line))
        previous = None if state.end_sequence else state
    return ranges


def _source_path(header, file_index: int, compilation_dir: str) -> str:
    legacy = header.version < 5
    file = header.file_entry[file_index - 1 if legacy else file_index]
    directory = ""
    if not legacy or file.dir_index:
        index = file.dir_index - 1 if legacy else file.dir_index
        directory = header.include_directory[index].decode("utf-8", errors="replace")
    name = file.name.decode("utf-8", errors="replace")
    return str(
        PurePosixPath(compilation_dir.replace("\\", "/"))
        / directory.replace("\\", "/")
        / name.replace("\\", "/")
    )
