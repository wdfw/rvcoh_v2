"""Paged DMEM storage values and ELF symbol names."""

from src.config import DISPLAY_CONFIG
from src.ui.theme import (
    DIM_TEXT,
    LINE_HEIGHT,
    PADDING,
    TEXT,
    draw_panel,
    draw_text,
    memory_word,
)

MIN_COLUMN_WIDTH = 280  # Address／DMEM／Name 每組欄位的參考寬度
TITLE_HEIGHT = 24  # DMEM 標題高度
WORD_BYTES = 4  # RV32 的 word 大小


class MemoryPanel:
    def __init__(self, system):
        self.system = system
        self.base = system.dmem.end_address - len(system.dmem)
        self.names = {}
        for name, address in system.image.symbols.items():
            if self.base <= address < system.dmem.end_address and name != "_end":
                self.names.setdefault(address, name)
        self.columns = 1
        self.row_count = 1
        self.row_offset = 0
        self.page = self.home_page

    @property
    def words_per_page(self) -> int:
        return self.columns * self.row_count

    @property
    def home_page(self) -> int:
        return (min(self.names, default=self.base) - self.base) // (
            self.words_per_page * WORD_BYTES
        )

    @property
    def page_count(self) -> int:
        return max(
            1,
            (len(self.system.dmem) + self.words_per_page * WORD_BYTES - 1)
            // (self.words_per_page * WORD_BYTES),
        )

    def resize(self, rect) -> None:
        first_word = self.page * self.words_per_page + self.row_offset
        self.columns = max(1, (rect.width - 2 * PADDING) // MIN_COLUMN_WIDTH)
        self.row_count = max(
            1, (rect.height - 2 * PADDING - TITLE_HEIGHT - 2 * LINE_HEIGHT) // LINE_HEIGHT
        )
        self.page, self.row_offset = divmod(first_word, self.words_per_page)

    def change_page(self, delta: int) -> None:
        self.page = min(max(0, self.page + delta), self.page_count - 1)
        self.row_offset = 0

    def scroll(self, delta: int) -> None:
        first_word = self.page * self.words_per_page + self.row_offset
        last_word = max(0, (len(self.system.dmem) - 1) // WORD_BYTES)
        first_word = min(max(0, first_word + delta), last_word)
        self.page, self.row_offset = divmod(first_word, self.words_per_page)

    def home(self) -> None:
        self.page = self.home_page
        self.row_offset = 0

    def rows(self):
        start = self.base + (self.page * self.words_per_page + self.row_offset) * WORD_BYTES
        rows = []
        for address in range(
            start,
            min(start + self.words_per_page * WORD_BYTES, self.system.dmem.end_address),
            WORD_BYTES,
        ):
            size = min(WORD_BYTES, self.system.dmem.end_address - address)
            stored = self.system.dmem.peek(address, size)
            rows.append((address, stored, self.names.get(address, "")))
        return rows

    def draw(self, surface, fonts, rect, decimal: bool):
        self.resize(rect)
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4))
        x, y = rect.left + PADDING, rect.top + PADDING
        width = (rect.width - 2 * PADDING) // self.columns
        try:
            draw_text(surface, fonts.title, "DMEM", (x, y), width=rect.width - 2 * PADDING)
            help_text = f"[↑↓]scroll [←→]page  {self.page + 1}/{self.page_count}  Home:data"
            draw_text(
                surface, fonts.small, help_text, (x, y + TITLE_HEIGHT), DIM_TEXT, rect.width - 16
            )
            y += TITLE_HEIGHT + LINE_HEIGHT
            value_width = fonts.small.size("-2147483648" if decimal else "00000000")[0] + 8
            for column in range(self.columns):
                self._draw_heading(surface, fonts, x + column * width, y, width, value_width)
            for index, row in enumerate(self.rows()):
                column, row_index = divmod(index, self.row_count)
                self._draw_word(
                    surface,
                    fonts,
                    x + column * width,
                    y + (row_index + 1) * LINE_HEIGHT,
                    width,
                    value_width,
                    row,
                    decimal,
                )
        finally:
            surface.set_clip(clip)

    def _draw_heading(self, surface, fonts, x, y, width, value_width):
        for offset, text in [
            (0, "Address"),
            (72, "DMEM"),
            (72 + value_width, "Name"),
        ]:
            draw_text(surface, fonts.small, text, (x + offset, y), DIM_TEXT, width - offset - 4)

    def _draw_word(self, surface, fonts, x, y, width, value_width, row, decimal):
        address, stored, name = row
        draw_text(
            surface, fonts.small, format(address, DISPLAY_CONFIG.address_format), (x, y), TEXT, 68
        )
        draw_text(
            surface, fonts.small, memory_word(stored, decimal), (x + 72, y), TEXT, value_width - 4
        )
        offset = 72 + value_width
        draw_text(surface, fonts.small, name, (x + offset, y), DIM_TEXT, width - offset - 4)
