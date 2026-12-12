"""Set/way cache storage, pending-set markers and cycle-to-cycle changes."""

import pygame

from src.config import DISPLAY_CONFIG
from src.core.cache import CoherentCacheLine
from src.core.event import EventComponent
from src.ui.hart_status import cache_request, event_status, status_color
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import (
    BORDER,
    DIM_TEXT,
    HIGHLIGHT,
    LINE_HEIGHT,
    MISS_ROW,
    PADDING,
    TEXT,
    draw_panel,
    draw_text,
    memory_word,
)

DATA_LEFT = 164  # set／way／tag／state 後方的資料起點
SCROLL_ROWS = 4  # PgUp／PgDn 每次移動列數


def line_state(line) -> str:
    if isinstance(line, CoherentCacheLine):
        return line.coherence_state.value
    return "VD" if line.valid and line.dirty else "V" if line.valid else "-"


def state_color(state: str):
    if state in ("M", "VD"):
        return (255, 120, 120)
    if state == "O":
        return (255, 175, 90)
    if state == "E":
        return (190, 150, 255)
    if state in ("S", "V"):
        return (120, 210, 140)
    return DIM_TEXT


class CachePanel:
    def __init__(self, cache, symbols):
        self.cache = cache
        self.symbols = symbols
        self.position = ScrollPosition()
        self.valid_only = False
        self.show_address = False
        self.follow_events = True
        self.remember()

    def remember(self) -> None:
        self.previous = {
            (index, way): self._snapshot(line)
            for index, ways in enumerate(self.cache.sets)
            for way, line in enumerate(ways)
        }

    def changed(self, index, way, line) -> bool:
        return self.previous[index, way] != self._snapshot(line)

    def rows(self):
        return [
            (index, way, line)
            for index, ways in enumerate(self.cache.sets)
            for way, line in enumerate(ways)
            if not self.valid_only or line.valid or self.changed(index, way, line)
        ]

    @property
    def offset(self):
        return self.position.top

    @offset.setter
    def offset(self, value):
        self.position.top = value

    def scroll(self, delta: int, visible_rows: int, step: int = SCROLL_ROWS, *, by_page=False):
        self.follow_events = False
        count = len(self.rows())
        self.position.resize(visible_rows, count)
        self.position.move(delta if by_page else delta * step, count, by_page=by_page)

    def home(self):
        self.follow_events = True

    def reset(self):
        self.offset = 0
        self.home()

    def _follow(self, rows, count, task):
        if not self.follow_events:
            return
        target = self._target(task)
        candidates = []
        if target is not None:
            tag, index, _ = self.cache.decode_address(target)
            candidates = [i for i, row in enumerate(rows) if row[0] == index]
            matches = [i for i in candidates if rows[i][2].valid and rows[i][2].tag == tag]
            candidates = matches or candidates
        if not candidates:
            candidates = [i for i, row in enumerate(rows) if self.changed(*row)]
        if candidates and not self.offset <= candidates[0] < self.offset + count:
            self.offset = candidates[0] // count * count

    @staticmethod
    def _target(task):
        if task is None or not task.events or task.events[-1].component is EventComponent.CPU:
            return None
        request = cache_request(task)
        return request.address if request is not None else task.events[-1].address

    @staticmethod
    def visible_rows(rect) -> int:
        return max(1, (rect.height - 2 * PADDING) // LINE_HEIGHT - 5)

    def draw(self, surface, fonts, rect, task, decimal, selected):
        draw_panel(surface, rect, selected)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4))
        x, y, width = rect.left + PADDING, rect.top + PADDING, rect.width - 2 * PADDING
        rows = self.rows()
        count = self.visible_rows(rect)
        status = self.cache.status.value.upper()
        self.position.resize(count, len(rows))
        self._follow(rows, count, task)
        try:
            pending_set = self._draw_heading(surface, fonts, x, y, width, task, status)
            y += 4 * LINE_HEIGHT
            for index, way, line in rows[self.offset : self.offset + count]:
                self._draw_line(
                    surface,
                    fonts,
                    x,
                    y,
                    width,
                    index,
                    way,
                    line,
                    decimal,
                    pending_set,
                    MISS_ROW if status == "MISS" else BORDER,
                )
                y += LINE_HEIGHT
            self._draw_footer(surface, fonts, rect, rows, count)
        finally:
            surface.set_clip(clip)

    def _draw_footer(self, surface, fonts, rect, rows, count):
        above, below = rows[: self.offset], rows[self.offset + count :]
        changed_above = sum(self.changed(*row) for row in above)
        changed_below = sum(self.changed(*row) for row in below)
        text = (
            f"{len(above)} above ({changed_above} changed), "
            f"{len(below)} below ({changed_below} changed)"
        )
        if above or below:
            text = "... " + text
        draw_text(
            surface,
            fonts.small,
            text,
            (rect.left + PADDING, rect.bottom - PADDING - LINE_HEIGHT),
            DIM_TEXT,
            rect.width - 2 * PADDING,
        )

    def _draw_heading(self, surface, fonts, x, y, width, task, status):
        config = self.cache.config
        valid = sum(line.valid for ways in self.cache.sets for line in ways)
        title = (
            f"H{self.cache.hart_id} L1 D$ {config.capacity_bytes} Byte / "
            f"{config.line_size_bytes} Byte / {config.associativity}-way"
        )
        draw_text(surface, fonts.small, title, (x, y), TEXT, width)
        mode = "valid" if self.valid_only else "all"
        follow = "on" if self.follow_events else "off"
        info = (
            f"{config.replacement} {valid} valid [V]{mode} [Home]follow:{follow} "
            "[↑↓]scroll [←→]page"
        )
        draw_text(surface, fonts.small, info, (x, y + LINE_HEIGHT), DIM_TEXT, width)
        pending_set, text = self._pending(task)
        if status is not None:
            text = f"{status} | {text}"
        draw_text(
            surface,
            fonts.small,
            text,
            (x, y + 2 * LINE_HEIGHT),
            status_color(status) if status else HIGHLIGHT if pending_set is not None else DIM_TEXT,
            width,
        )
        self._draw_columns(surface, fonts, x, y + 3 * LINE_HEIGHT, width)
        return pending_set

    def _draw_columns(self, surface, fonts, x, y, width):
        for offset, text in [
            (0, "set"),
            (32, "way"),
            (64, "line" if self.show_address else "tag"),
            (136, "st"),
            (DATA_LEFT, "data (32-bit words)"),
        ]:
            draw_text(
                surface,
                fonts.small,
                text,
                (x + offset, y),
                DIM_TEXT,
                width - offset,
            )

    def _pending(self, task):
        target = self._target(task)
        if target is None:
            return None, "Idle  [T]tag/line"
        event = task.events[-1]
        _, index, offset = self.cache.decode_address(target)
        address = DISPLAY_CONFIG.format_address(target - offset)
        text = f"{event_status(event)} set {index} target {address}"
        return index, text

    def _draw_line(
        self, surface, fonts, x, y, width, index, way, line, decimal, pending_set, pending_color
    ):
        changed = self.changed(index, way, line)
        if index == pending_set:
            pygame.draw.rect(surface, pending_color, (x, y, width, LINE_HEIGHT))
        if changed:
            pygame.draw.rect(surface, HIGHLIGHT, (x, y, width, LINE_HEIGHT), 1)
        visible = line.valid or changed
        address = self.cache.block_address(index, line)
        tag = (
            format(address if self.show_address else line.tag, DISPLAY_CONFIG.address_format)
            if visible
            else "--------"
        )
        state = line_state(line) + ("!" if changed and not line.valid else "")
        for offset, text, color, size in [
            (0, str(index), TEXT, 30),
            (32, str(way), TEXT, 22),
            (64, tag, TEXT, 68),
            (136, state, state_color(line_state(line)), 26),
        ]:
            draw_text(surface, fonts.small, text, (x + offset, y), color, size)
        self._draw_data(surface, fonts, x, y, width, line, address, visible, decimal)

    def _draw_data(self, surface, fonts, x, y, width, line, address, visible, decimal):
        cell_width = fonts.small.size("-2147483648" if decimal else "00000000")[0] + 8
        words = max(0, (width - DATA_LEFT - 24) // cell_width)
        data = line.data[: words * 4]
        offset = DATA_LEFT
        for index in range(0, len(data), 4):
            value = int.from_bytes(data[index : index + 4], "little")
            text = memory_word(value, decimal) if visible else "--------"
            draw_text(
                surface,
                fonts.small,
                text,
                (x + offset, y),
                TEXT if visible else DIM_TEXT,
                cell_width - 4,
            )
            offset += cell_width
        if len(data) < len(line.data):
            draw_text(surface, fonts.small, "...", (x + offset, y), DIM_TEXT, width - offset)
        elif visible and width - offset >= 32:
            names = [
                name
                for name, target in self.symbols.items()
                if address <= target < address + len(line.data)
            ]
            draw_text(
                surface, fonts.small, ",".join(names), (x + offset, y), DIM_TEXT, width - offset
            )

    @staticmethod
    def _snapshot(line):
        return line.tag, line.valid, line.dirty, line_state(line), bytes(line.data)
