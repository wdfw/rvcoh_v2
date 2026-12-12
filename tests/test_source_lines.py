"""DWARF ranges, portable paths and source rendering without changing CPU state."""

from types import SimpleNamespace as NS

import pygame
import pytest

from src.core.elf import ELFImage, SourceRange
from src.memory.loader import ELFLoader
from src.memory.source_lines import _program_ranges, _source_path
from src.ui import source_panel
from src.ui.source_panel import SourceFiles, draw_source
from src.ui.theme import HIGHLIGHT, Fonts
from tests.program_paths import EXAMPLE_ROOT
from tests.test_loader import make_elf

ROOT = EXAMPLE_ROOT


@pytest.mark.parametrize("version", [4, 5])
def test_file_and_directory_indices(version):
    legacy = version == 4
    header = NS(
        version=version,
        file_entry=[NS(name=b"main.c", dir_index=1 if legacy else 0)],
        include_directory=[b"src"],
    )
    assert _source_path(header, 1 if legacy else 0, ".") == "src/main.c"
    assert _source_path(header, 1 if legacy else 0, "/project") == "/project/src/main.c"
    header.file_entry[0].name = b"/other/main.c"
    assert _source_path(header, 1 if legacy else 0, "/project") == "/other/main.c"


def test_legacy_directory_zero_and_windows_separators():
    header = NS(version=4, file_entry=[NS(name=b"src\\main.c", dir_index=0)], include_directory=[])
    assert _source_path(header, 1, "C:\\project") == "C:/project/src/main.c"


def test_duplicate_rows_end_sequence_gaps_and_unknown_line():
    header = NS(version=5, file_entry=[NS(name=b"main.c", dir_index=0)], include_directory=[b"."])
    rows = [
        (0, 1, False),
        (0, 2, False),
        (4, 0, False),
        (8, 3, False),
        (12, 3, True),
        (20, 9, False),
        (24, 9, True),
    ]
    entries = [
        NS(state=NS(address=pc, line=line, end_sequence=end, file=0)) for pc, line, end in rows
    ]
    entries.insert(2, NS(state=None))
    ranges = _program_ranges(NS(header=header, get_entries=lambda: entries), ".")
    image = ELFImage(0, (), {}, tuple(ranges))
    assert [(r.start_address, r.end_address, r.line) for r in ranges] == [
        (0, 4, 2),
        (8, 12, 3),
        (20, 24, 9),
    ]
    assert image.source_at(3).line == 2
    assert image.source_at(20).line == 9
    for pc in (-1, 4, 7, 12, 19, 24):
        assert image.source_at(pc) is None


@pytest.mark.parametrize("case", ["atomic", "two_harts"])
def test_real_debug_elf_paths_resolve_from_project_root(case, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    image = ELFLoader(ROOT / f"programs/scenarios/{case}/main.elf").parse()
    source = image.source_at(image.symbols["main"])
    assert source.path == f"programs/scenarios/{case}/main.c"
    files = SourceFiles(ROOT)
    assert files.read(source.path)[source.line - 1].strip()
    assert image.source_at(image.entry_point).path == "programs/runtime/crt0.S"


def test_elf_without_debug_remains_loadable():
    image = ELFLoader(make_elf()).parse()
    assert image.source_ranges == () and image.source_at(image.entry_point) is None


@pytest.fixture
def source_canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.display.set_mode((480, 100)), Fonts()
    pygame.quit()


def test_source_line_highlight_and_context(source_canvas, monkeypatch, tmp_path):
    surface, fonts = source_canvas
    (tmp_path / "main.c").write_text("int main() {\n    return 0;\n}\n", encoding="utf-8")
    image = ELFImage(0, (), {}, (SourceRange(0, 4, "main.c", 2),))
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *args: calls.append(args))
    draw_source(surface, fonts, surface.get_rect(), image, 0, SourceFiles(tmp_path))
    assert calls[0][2] == "main.c:2"
    selected = [call for call in calls if call[4] == HIGHLIGHT]
    assert len(selected) == 1 and "return 0;" in selected[0][2]
    assert selected[0][2].startswith(">")
    assert any("int main()" in call[2] for call in calls)


@pytest.mark.parametrize(
    "mode,message",
    [
        ("no_debug", "No DWARF"),
        ("gap", "No source line"),
        ("missing", "Source file unavailable"),
        ("outside", "Source line outside file"),
    ],
)
def test_source_fallback_messages(source_canvas, monkeypatch, tmp_path, mode, message):
    surface, fonts = source_canvas
    (tmp_path / "main.c").write_text("int main() {}", encoding="utf-8")
    ranges = (
        ()
        if mode == "no_debug"
        else (SourceRange(4, 8, "missing.c" if mode == "missing" else "main.c", 99),)
    )
    image = ELFImage(4, (), {}, ranges)
    calls = []
    monkeypatch.setattr(source_panel, "draw_text", lambda *args: calls.append(args[2]))
    draw_source(
        surface, fonts, surface.get_rect(), image, 0 if mode == "gap" else 4, SourceFiles(tmp_path)
    )
    assert any(message in text for text in calls)
