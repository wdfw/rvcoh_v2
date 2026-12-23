"""Read local source files and highlight the DWARF line for the current PC."""

from pathlib import Path

import pygame

from src.config import DISPLAY_CONFIG
from src.ui.disassembly_panel import DisassemblyPanel
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import (
    BORDER,
    DIM_TEXT,
    HIGHLIGHT,
    LINE_HEIGHT,
    PADDING,
    draw_overflow,
    draw_panel,
    draw_text,
)


class SourceFiles:
    def __init__(self, root: Path):
        self.root = root
        self.files: dict[str, list[str] | None] = {}

    def read(self, path: str) -> list[str] | None:
        if path not in self.files:
            try:
                self.files[path] = (
                    (self.root / path).read_text(encoding="utf-8", errors="replace").splitlines()
                )
            except OSError:
                self.files[path] = None
        return self.files[path]


class SourcePanel:
    def __init__(self, image, hart, files):
        self.image, self.hart, self.files = image, hart, files
        self.rows = 1
        self.disassembly = DisassemblyPanel(image, hart)
        self.reset()

    def reset(self):
        self.position = ScrollPosition()
        self.follow_pc = True
        self.path = None
        self.last_source_pc = None
        self.source_error = ""
        self.show_assembly = False
        self.disassembly.reset()

    def home(self):
        if self.show_assembly:
            self.disassembly.follow_pc = True
        else:
            self.offset = None

    @property
    def displayed_pc(self):
        return self.hart.pc if self.last_source_pc is None else self.last_source_pc

    @property
    def offset(self):
        return None if self.follow_pc else self.position.top

    @offset.setter
    def offset(self, value):
        self.follow_pc = value is None
        if value is not None:
            self.position.top = value

    def scroll(self, delta, *, by_page=False):
        if self.show_assembly:
            self.disassembly.rows = self.rows
            self.disassembly.scroll(delta, by_page=by_page)
            return
        source = self.remember_location()
        lines = self.files.read(source.path) if source else None
        if not lines:
            return
        start = self.offset
        if start is None:
            start = max(0, min(source.line - 1 - self.rows // 2, len(lines) - self.rows))
        self.position.top = start
        self.position.resize(self.rows, len(lines))
        self.position.move(delta, len(lines), by_page=by_page)
        self.follow_pc = False

    def remember_location(self):
        """Retain the latest readable source location independently for this Hart."""
        source = self.image.source_at(self.hart.pc)
        lines = self.files.read(source.path) if source else None
        self.source_error = self._source_error(source, lines)
        if source is not None and lines and 1 <= source.line <= len(lines):
            if source.path != self.path:
                self.path, self.offset = source.path, None
            self.last_source_pc = self.hart.pc
        return self.image.source_at(self.displayed_pc)

    def _source_error(self, source, lines):
        if source is None:
            reason = "No source mapping" if self.image.source_ranges else "No DWARF"
            return f"PC {DISPLAY_CONFIG.format_address(self.hart.pc)} ({reason.lower()})"
        location = f"{Path(source.path).name}:{source.line}"
        if lines is None:
            return f"{location} (source unavailable)"
        if not 1 <= source.line <= len(lines):
            return f"{location} (line out of range)"
        return ""

    def draw(self, surface, fonts, rect):
        self.remember_location()
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        try:
            x, y = rect.x + PADDING, rect.y + PADDING
            width = max(0, rect.w - 2 * PADDING)
            title = "Assembly" if self.show_assembly else "Code"
            if self.show_assembly:
                self.disassembly.sync()
            following = self.disassembly.follow_pc if self.show_assembly else self.follow_pc
            draw_text(surface, fonts.small, title, (x, y), width=width)
            draw_text(
                surface,
                fonts.small,
                f"follow: {'H' + str(self.hart.hart_id) if following else 'off'}",
                (x, y + LINE_HEIGHT),
                DIM_TEXT,
                width,
            )
            footer_y = rect.bottom - PADDING - LINE_HEIGHT
            content = pygame.Rect(
                x, y + 2 * LINE_HEIGHT, width, max(0, footer_y - y - 2 * LINE_HEIGHT)
            )
            self.rows = max(0, (content.h - LINE_HEIGHT) // LINE_HEIGHT)
            lines = self.files.read(self.path) if self.path else None
            self.position.resize(self.rows, len(lines or []))
            self._draw_content(surface, fonts, content)
            draw_text(
                surface,
                fonts.small,
                "[Shift+C]toggle [↑↓]scroll [←→]page [Home]PC",
                (x, footer_y),
                DIM_TEXT,
                width,
            )
        finally:
            surface.set_clip(clip)

    def _draw_content(self, surface, fonts, rect):
        if rect.h < LINE_HEIGHT:
            return
        if self.show_assembly:
            self.disassembly.draw(surface, fonts, rect, self.rows)
            return
        if self.last_source_pc is None:
            draw_text(surface, fonts.small, self.source_error, rect.topleft, DIM_TEXT, rect.width)
            return
        draw_source(
            surface,
            fonts,
            rect,
            self.image,
            self.displayed_pc,
            self.files,
            first=None if self.offset is None else self.offset + 1,
            max_rows=self.rows,
            location_text=self.source_error or None,
        )


def draw_source(
    surface,
    fonts,
    rect,
    image,
    pc: int,
    files: SourceFiles,
    *,
    first=None,
    max_rows=7,
    location_text=None,
):
    source = image.source_at(pc)
    if source is None:
        message = (
            "No source line for this PC"
            if image.source_ranges
            else "No DWARF source lines (compile with -g)"
        )
        draw_text(surface, fonts.small, message, rect.topleft, DIM_TEXT, rect.width)
        return
    draw_text(
        surface,
        fonts.small,
        location_text or f"{source.path}:{source.line}",
        rect.topleft,
        DIM_TEXT,
        rect.width,
    )
    y = rect.top + LINE_HEIGHT
    lines = files.read(source.path)
    if lines is None or not 1 <= source.line <= len(lines):
        message = "Source file unavailable" if lines is None else "Source line outside file"
        draw_text(surface, fonts.small, message, (rect.left, y), DIM_TEXT, rect.width)
        return
    rows = max(0, min(max_rows, (rect.height - LINE_HEIGHT) // LINE_HEIGHT))
    _draw_lines(surface, fonts, rect, lines, source.line, rows, first)
    if rows < max_rows:
        draw_overflow(surface, fonts.small, surface.get_clip())


def _draw_lines(surface, fonts, rect, lines, current: int, rows: int, first=None):
    y = rect.top + LINE_HEIGHT
    if first is None:
        first = max(1, min(current - rows // 2, len(lines) - rows + 1))
    else:
        first = max(1, min(first, len(lines)))
    for number in range(first, min(first + rows, len(lines) + 1)):
        selected = number == current
        if selected:
            pygame.draw.rect(surface, BORDER, (rect.left, y, rect.width, LINE_HEIGHT))
        text = f"{'>' if selected else ' '} {number:4}  {lines[number - 1].expandtabs(4)}"
        draw_text(
            surface,
            fonts.small,
            text,
            (rect.left, y),
            HIGHLIGHT if selected else DIM_TEXT,
            rect.width,
        )
        y += LINE_HEIGHT
