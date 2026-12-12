"""Guest stdout history with Hart IDs and publication cycles."""

import pygame

from src.ui.scroll_position import ScrollPosition
from src.ui.theme import DIM_TEXT, LINE_HEIGHT, PADDING, draw_panel, draw_text


class TerminalPanel:
    def __init__(self, console):
        self.console = console
        self.position = ScrollPosition()
        self.follow_latest = True
        self.rows = 1

    def lines(self):
        records = list(self.console.records)
        records += [
            (hart, self.console.pending_cycles[hart], data)
            for hart, data in self.console.pending.items()
            if data
        ]
        return [
            f"[Hart {hart} / Cycle {cycle}] {data.decode('utf-8', errors='replace')}"
            for hart, cycle, data in records
        ]

    @property
    def offset(self):
        if self.follow_latest:
            return 0
        return max(0, len(self.lines()) - self.rows - self.position.top)

    @offset.setter
    def offset(self, value):
        self.follow_latest = value == 0
        self.position.top = max(0, len(self.lines()) - self.rows - value)

    def scroll(self, delta, *, by_page=False):
        count = len(self.lines())
        if self.follow_latest:
            self.position.top = max(0, count - self.rows)
        self.position.resize(self.rows, count)
        self.position.move(-delta, count, by_page=by_page)
        self.follow_latest = False

    def handle_key(self, key):
        if key == pygame.K_PAGEUP:
            self.scroll(1, by_page=True)
        elif key == pygame.K_PAGEDOWN:
            self.scroll(-1, by_page=True)
        elif key == pygame.K_HOME:
            self.scroll(len(self.lines()))
        elif key == pygame.K_END:
            self.offset = 0

    def draw(self, surface, fonts, rect):
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        x, y = rect.left + PADDING, rect.top + PADDING
        width = rect.width - 2 * PADDING
        draw_text(surface, fonts.title, "Terminal / stdout", (x, y), width=width)
        y += 28
        draw_text(surface, fonts.small, "[↑↓]scroll [←→]page [End]latest", (x, y), DIM_TEXT, width)
        y += LINE_HEIGHT
        self.rows = max(1, (rect.bottom - PADDING - y) // LINE_HEIGHT)
        lines = self.lines()
        if self.follow_latest:
            self.position.top = max(0, len(lines) - self.rows)
        self.position.resize(self.rows, len(lines))
        start = self.position.top
        for line in lines[start : start + self.rows]:
            draw_text(surface, fonts.small, line, (x, y), width=width)
            y += LINE_HEIGHT
        if not lines:
            draw_text(surface, fonts.small, "No stdout yet", (x, y), DIM_TEXT, width)
        surface.set_clip(clip)
