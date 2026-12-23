"""Set/way cache storage, pending-set markers and cycle-to-cycle changes."""

from bisect import bisect_left

import pygame

from src.config import DISPLAY_CONFIG
from src.config.hart import WORD_MASK
from src.core.cache import CoherentCacheLine
from src.core.event import EventComponent
from src.ui.cache_rows import CacheRows
from src.ui.goto_control import GOTO_HEIGHT, GoToControl
from src.ui.hart_status import cache_request, event_status, status_color
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import (
    BORDER,
    DIM_TEXT,
    HIGHLIGHT,
    HIT_ROW,
    LINE_HEIGHT,
    MISS_ROW,
    PADDING,
    TEXT,
    draw_panel,
    draw_text,
    format_word,
)

UPDATED_LEFT = 164
DATA_LEFT = 236  # set / way / tag / state / updated cycle, then data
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
        self.line_symbols = {}
        for name, address in symbols.items():
            block = address // cache.config.line_size_bytes * cache.config.line_size_bytes
            self.line_symbols.setdefault(block, []).append(name)
        self.address_widths = (
            len(DISPLAY_CONFIG.format_address(WORD_MASK)),
            len(format(WORD_MASK, DISPLAY_CONFIG.address_format)),
            len(str(cache.config.num_sets - 1)),
            len(str(cache.config.line_size_bytes - 1)),
        )
        self.position = ScrollPosition()
        self.valid_only = False
        self.show_address = False
        self.follow_events = True
        self.goto = GoToControl(self.go_to, mode="Set")
        self._initialize_tracking()

    def go_to(self, mode, index):
        if mode != "Set":
            raise ValueError("Cache navigation uses Set")
        if not 0 <= index < self.cache.config.num_sets:
            raise ValueError(f"Set must be 0..{self.cache.config.num_sets - 1}")
        self.valid_only = False
        self.follow_events = False
        self.offset = index * self.cache.config.associativity

    def _initialize_tracking(self):
        self.previous = {}
        self._pending_changes = set()
        self._changed = set()
        self._locations = {}
        self._valid = set()
        self._filtered = []
        self.updated_cycles = {}
        for index, ways in enumerate(self.cache.sets):
            for way, line in enumerate(ways):
                key = index, way
                self._locations[id(line)] = key
                self.updated_cycles[key] = None
                if line.valid:
                    flat = self._flat(key)
                    self._valid.add(flat)
                    self._filtered.append(flat)
        self.cache.set_change_observer(self._capture_change)

    def _flat(self, key):
        return key[0] * self.cache.config.associativity + key[1]

    def _capture_change(self, line):
        key = self._locations[id(line)]
        if key not in self.previous:
            self.previous[key] = self._snapshot(line)
        self._pending_changes.add(key)

    def _set_filtered(self, flat, visible):
        position = bisect_left(self._filtered, flat)
        present = position < len(self._filtered) and self._filtered[position] == flat
        if visible and not present:
            self._filtered.insert(position, flat)
        elif present and not visible:
            self._filtered.pop(position)

    def _sync_changes(self):
        for key in self._pending_changes:
            line = self.cache.sets[key[0]][key[1]]
            flat = self._flat(key)
            if line.valid:
                self._valid.add(flat)
            else:
                self._valid.discard(flat)
            changed = self.previous[key] != self._snapshot(line)
            if changed:
                self._changed.add(key)
            else:
                self._changed.discard(key)
            self._set_filtered(flat, line.valid or changed)
        self._pending_changes.clear()

    def remember(self) -> None:
        """Start a cycle without copying untouched cache lines."""
        self._sync_changes()
        for key in self._changed:
            flat = self._flat(key)
            self._set_filtered(flat, flat in self._valid)
        self.previous.clear()
        self._changed.clear()

    def changed(self, index, way, line) -> bool:
        self._sync_changes()
        return (index, way) in self._changed

    def record_updates(self, cycle):
        """Capture every simulated cycle, even when this Hart's tab is hidden."""
        self._sync_changes()
        for key in self._changed:
            self.updated_cycles[key] = cycle

    def rows(self):
        self._sync_changes()
        indices = self._filtered if self.valid_only else range(len(self.updated_cycles))
        return CacheRows(self.cache, indices)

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
        self._initialize_tracking()
        self.goto.reset()

    def _follow(self, rows, count, task):
        if not self.follow_events:
            return
        target = self._target(task)
        candidates = []
        if target is not None:
            tag, index, _ = self.cache.decode_address(target)
            candidates = [
                position
                for way in range(self.cache.config.associativity)
                if (position := rows.position(self._flat((index, way)))) is not None
            ]
            matches = [i for i in candidates if rows[i][2].valid and rows[i][2].tag == tag]
            candidates = matches or candidates
        if not candidates:
            candidates = sorted(
                position
                for key in self._changed
                if (position := rows.position(self._flat(key))) is not None
            )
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
        return max(1, (rect.height - 2 * PADDING - GOTO_HEIGHT) // LINE_HEIGHT - 7)

    def draw(self, surface, fonts, rect, task, selected):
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
            y += 5 * LINE_HEIGHT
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
                    pending_set,
                    MISS_ROW if status == "MISS" else HIT_ROW if status == "HIT" else BORDER,
                )
                y += LINE_HEIGHT
            self._draw_footer(surface, fonts, rect, rows, count)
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

    def _draw_footer(self, surface, fonts, rect, rows, count):
        above, below = self.offset, max(0, len(rows) - self.offset - count)
        positions = [rows.position(self._flat(key)) for key in self._changed]
        changed_above = sum(p is not None and p < self.offset for p in positions)
        changed_below = sum(p is not None and p >= self.offset + count for p in positions)
        text = f"{above} above ({changed_above} changed), {below} below ({changed_below} changed)"
        if above or below:
            text = "... " + text
        draw_text(
            surface,
            fonts.small,
            text,
            (rect.left + PADDING, rect.bottom - PADDING - 2 * LINE_HEIGHT - GOTO_HEIGHT),
            DIM_TEXT,
            rect.width - 2 * PADDING,
        )
        draw_text(
            surface,
            fonts.small,
            "" if self.goto.error else "[V]filter [T]tag/line [Home]follow [↑↓]scroll [←→]page",
            (rect.left + PADDING, rect.bottom - PADDING - LINE_HEIGHT - GOTO_HEIGHT),
            DIM_TEXT,
            rect.width - 2 * PADDING,
        )

    def _draw_heading(self, surface, fonts, x, y, width, task, status):
        config = self.cache.config
        valid = len(self._valid)
        title = (
            f"H{self.cache.hart_id} L1 D$ {config.capacity_bytes} Byte / "
            f"{config.line_size_bytes} Byte / {config.associativity}-way"
        )
        draw_text(surface, fonts.small, title, (x, y), TEXT, width)
        mode = "valid" if self.valid_only else "all"
        follow = f"H{self.cache.hart_id}" if self.follow_events else "off"
        info = f"{config.replacement} {valid} valid  filter:{mode}  follow: {follow}"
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
        draw_text(
            surface,
            fonts.small,
            self._address_text(task),
            (x, y + 3 * LINE_HEIGHT),
            DIM_TEXT,
            width,
        )
        self._draw_columns(surface, fonts, x, y + 4 * LINE_HEIGHT, width)
        return pending_set

    def _address_text(self, task):
        target = self._target(task)
        if target is None:
            values = ["-" * width for width in self.address_widths]
        else:
            tag, index, offset = self.cache.decode_address(target)
            address = format(target, DISPLAY_CONFIG.address_format).zfill(
                self.address_widths[0] - 2
            )
            values = (
                f"0x{address}",
                format(tag, DISPLAY_CONFIG.address_format),
                str(index),
                str(offset),
            )
            values = [
                value.zfill(width) for value, width in zip(values, self.address_widths, strict=True)
            ]
        return " │ ".join(
            f"{label}: {value}"
            for label, value in zip(("add", "Tag", "Set", "Offset"), values, strict=True)
        )

    def _draw_columns(self, surface, fonts, x, y, width):
        for offset, text in [
            (0, "set"),
            (32, "way"),
            (64, "line" if self.show_address else "tag"),
            (136, "st"),
            (UPDATED_LEFT, "Updated"),
            (DATA_LEFT, "data"),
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
            return None, "Idle"
        event = task.events[-1]
        _, index, offset = self.cache.decode_address(target)
        address = DISPLAY_CONFIG.format_address(target - offset)
        text = f"{event_status(event)} set {index} target {address}"
        return index, text

    def _draw_line(self, surface, fonts, x, y, width, index, way, line, pending_set, pending_color):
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
        updated = self.updated_cycles[index, way]
        for offset, text, color, size in [
            (0, str(index), TEXT, 30),
            (32, str(way), TEXT, 22),
            (64, tag, TEXT, 68),
            (136, state, state_color(line_state(line)), 26),
            (UPDATED_LEFT, "-" if updated is None else str(updated), DIM_TEXT, 68),
        ]:
            draw_text(surface, fonts.small, text, (x + offset, y), color, size)
        self._draw_data(surface, fonts, x, y, width, line, address, visible)

    def _draw_data(self, surface, fonts, x, y, width, line, address, visible):
        cell_width = fonts.small.size("00000000")[0] + 8
        words = max(0, (width - DATA_LEFT - 24) // cell_width)
        data = line.data[: words * 4]
        offset = DATA_LEFT
        for index in range(0, len(data), 4):
            value = int.from_bytes(data[index : index + 4], "little")
            text = format_word(value) if visible else "--------"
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
            names = self.line_symbols.get(address, ())
            draw_text(
                surface, fonts.small, ",".join(names), (x + offset, y), DIM_TEXT, width - offset
            )

    @staticmethod
    def _snapshot(line):
        return line.tag, line.valid, line.dirty, line_state(line), bytes(line.data)
