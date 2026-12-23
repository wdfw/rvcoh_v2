"""Paged DMEM storage values and ELF symbol names."""

import pygame

from src.config import DISPLAY_CONFIG
from src.core.event import EventComponent, EventOperation
from src.ui.goto_control import GOTO_HEIGHT, GoToControl
from src.ui.theme import (
    DIM_TEXT,
    HIGHLIGHT,
    LINE_HEIGHT,
    PADDING,
    PC_TEXT,
    TEXT,
    draw_panel,
    draw_pc_background,
    draw_text,
    format_word,
    hart_color,
)

MIN_COLUMN_WIDTH = 280  # Address／DMEM／Name 每組欄位的參考寬度
TITLE_HEIGHT = 24  # DMEM 標題高度
WORD_BYTES = 4  # RV32 的 word 大小
MEMORY_OPERATIONS = (
    EventOperation.READ,
    EventOperation.WRITE,
    EventOperation.ATOMIC,
    EventOperation.LOAD_RESERVED,
    EventOperation.STORE_CONDITIONAL,
)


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
        self.changed_words = set()
        self.changed_cycle = None
        self.goto = GoToControl(self.go_to)
        self.follow_access = True
        self.last_accesses = {}
        self._observed_tasks = {}

    def go_to(self, mode, address):
        if not self.base <= address < self.system.dmem.end_address:
            raise ValueError("Address outside DMEM")
        first_word = (address - self.base) // WORD_BYTES
        self.page, self.row_offset = divmod(first_word, self.words_per_page)
        self.follow_access = False

    def record_accesses(self):
        """Remember new DMEM events, including zero-cycle and hidden-panel accesses."""
        observed = {}
        for task in (*self.system.transactions, *self.system.active_transactions):
            if task is None or id(task) in observed:
                continue
            previous, start = self._observed_tasks.get(id(task), (None, 0))
            if previous is not task:
                start = 0
            for event in task.events[start:]:
                if (
                    event.component is not EventComponent.MEMORY
                    or event.operation not in MEMORY_OPERATIONS
                    or event.address is None
                    or not self.base <= event.address < self.system.dmem.end_address
                ):
                    continue
                owner = task.hart_id if event.writer_hart_id is None else event.writer_hart_id
                cycle = event.start_cycle if event.start_cycle is not None else self.system.cycle
                if cycle >= self.last_accesses.get(owner, (-1, 0))[0]:
                    self.last_accesses[owner] = cycle, event.address
            observed[id(task)] = task, len(task.events)
        self._observed_tasks = observed

    def sync(self, selected):
        self.record_accesses()
        if self.follow_access and selected in self.last_accesses:
            address = self.last_accesses[selected][1]
            first_word = (address - self.base) // WORD_BYTES
            self.page, self.row_offset = first_word // self.words_per_page, 0

    def record_changes(self, addresses, cycle):
        self.changed_words = {
            self.base + (address - self.base) // WORD_BYTES * WORD_BYTES for address in addresses
        }
        self.changed_cycle = cycle

    def reset(self):
        self.changed_words.clear()
        self.changed_cycle = None
        self.last_accesses.clear()
        self._observed_tasks.clear()
        self.home()
        self.goto.reset()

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
            1,
            (rect.height - 2 * PADDING - TITLE_HEIGHT - 4 * LINE_HEIGHT - GOTO_HEIGHT)
            // LINE_HEIGHT,
        )
        self.page, self.row_offset = divmod(first_word, self.words_per_page)

    def change_page(self, delta: int) -> None:
        self.follow_access = False
        self.page = min(max(0, self.page + delta), self.page_count - 1)
        self.row_offset = 0

    def scroll(self, delta: int) -> None:
        self.follow_access = False
        first_word = self.page * self.words_per_page + self.row_offset
        last_word = max(0, (len(self.system.dmem) - 1) // WORD_BYTES)
        first_word = min(max(0, first_word + delta), last_word)
        self.page, self.row_offset = divmod(first_word, self.words_per_page)

    def home(self, selected=0) -> None:
        self.follow_access = True
        self.page = self.home_page
        self.row_offset = 0
        self.sync(selected)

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

    def active_accesses(self):
        """Use typed DMEM request ranges, not cache stores or parsed log messages."""
        accesses = []
        for task in self.system.active_transactions:
            if not task.events:
                continue
            event = task.events[-1]
            if (
                event.component is not EventComponent.MEMORY
                or event.operation not in MEMORY_OPERATIONS
                or event.completed_cycle is not None
                or event.address is None
                or event.size is None
                or event.size <= 0
            ):
                continue
            owner = task.hart_id if event.writer_hart_id is None else event.writer_hart_id
            accesses.append((event.address, event.address + event.size, owner))
        return accesses

    def draw(self, surface, fonts, rect, selected=0):
        self.resize(rect)
        self.sync(selected)
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4))
        x, y = rect.left + PADDING, rect.top + PADDING
        width = (rect.width - 2 * PADDING) // self.columns
        accesses = self.active_accesses()
        try:
            draw_text(surface, fonts.title, "DMEM", (x, y), width=rect.width - 2 * PADDING)
            y += TITLE_HEIGHT
            for i, hart in enumerate(self.system.harts):
                cell_width = max(0, rect.width - 2 * PADDING) // len(self.system.harts)
                draw_text(
                    surface,
                    fonts.small,
                    f"H{hart.hart_id}",
                    (x + i * cell_width, y),
                    hart_color(hart.hart_id),
                    cell_width,
                )
            y += LINE_HEIGHT
            status = (
                f"Page {self.page + 1}/{self.page_count}  "
                f"follow: {'H' + str(selected) if self.follow_access else 'off'}"
            )
            draw_text(surface, fonts.small, status, (x, y), DIM_TEXT, rect.width - 16)
            y += LINE_HEIGHT
            value_width = fonts.small.size("00000000")[0] + 8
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
                    [
                        owner
                        for start, end, owner in accesses
                        if start < row[0] + WORD_BYTES and row[0] < end
                    ],
                )
            draw_text(
                surface,
                fonts.small,
                "" if self.goto.error else "[↑↓]scroll [←→]page [Home]follow",
                (x, rect.bottom - PADDING - GOTO_HEIGHT - LINE_HEIGHT),
                DIM_TEXT,
                rect.width - 2 * PADDING,
            )
            self.goto.draw(
                surface,
                fonts,
                pygame.Rect(
                    rect.x + PADDING,
                    rect.bottom - PADDING - GOTO_HEIGHT,
                    max(0, rect.w - 2 * PADDING),
                    GOTO_HEIGHT,
                ),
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

    def _draw_word(self, surface, fonts, x, y, width, value_width, row, harts=()):
        address, stored, name = row
        area = pygame.Rect(x, y, max(0, width - 4), LINE_HEIGHT)
        if harts:
            draw_pc_background(surface, area, harts)
        color = PC_TEXT if harts else TEXT
        draw_text(
            surface, fonts.small, format(address, DISPLAY_CONFIG.address_format), (x, y), color, 68
        )
        draw_text(surface, fonts.small, format_word(stored), (x + 72, y), color, value_width - 4)
        offset = 72 + value_width
        draw_text(
            surface,
            fonts.small,
            name,
            (x + offset, y),
            PC_TEXT if harts else DIM_TEXT,
            width - offset - 4,
        )
        if self.changed_cycle == self.system.cycle and address in self.changed_words:
            pygame.draw.rect(surface, HIGHLIGHT, area, 1)
