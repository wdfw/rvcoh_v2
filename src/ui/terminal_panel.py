"""Ordered input/output transcript with per-Hart colors."""

import pygame

from src.ui.scroll_position import ScrollPosition
from src.ui.terminal_input import INPUT_HEIGHT, TerminalInput
from src.ui.theme import DIM_TEXT, LINE_HEIGHT, PADDING, draw_panel, draw_text, hart_color


class TerminalPanel:
    def __init__(self, console):
        self.console = console
        self.position = ScrollPosition()
        self.follow_latest = True
        self.rows = 1
        self.input = TerminalInput(console)

    def lines(self, start=0, stop=None):
        return [
            f"[Hart {row.hart_id} / Cycle {row.cycle}] "
            + ("> " if row.is_input else "")
            + row.data.decode("utf-8", errors="replace")
            for row in self.console.display_lines[start:stop]
        ]

    @property
    def offset(self):
        if self.follow_latest:
            return 0
        return max(0, len(self.console.display_lines) - self.rows - self.position.top)

    @offset.setter
    def offset(self, value):
        self.follow_latest = value == 0
        self.position.top = max(0, len(self.console.display_lines) - self.rows - value)

    def scroll(self, delta, *, by_page=False):
        count = len(self.console.display_lines)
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
            self.scroll(len(self.console.display_lines))
        elif key == pygame.K_END:
            self.offset = 0

    def draw(self, surface, fonts, rect):
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        x, y = rect.left + PADDING, rect.top + PADDING
        width = rect.width - 2 * PADDING
        draw_text(surface, fonts.title, "Terminal", (x, y), width=width)
        y += 28
        input_top = max(y + LINE_HEIGHT, rect.bottom - PADDING - INPUT_HEIGHT)
        footer_y = input_top - LINE_HEIGHT
        self.rows = max(1, (footer_y - y) // LINE_HEIGHT)
        surface.set_clip(
            pygame.Rect(x, y, max(0, width), max(0, footer_y - y)).clip(surface.get_clip())
        )
        count = len(self.console.display_lines)
        if self.follow_latest:
            self.position.top = max(0, count - self.rows)
        self.position.resize(self.rows, count)
        start = self.position.top
        for index, line in enumerate(self.lines(start, start + self.rows), start):
            color = hart_color(self.console.display_lines[index].hart_id)
            draw_text(surface, fonts.small, line, (x, y), color, width=width)
            y += LINE_HEIGHT
        if not count:
            draw_text(surface, fonts.small, "No messages yet", (x, y), DIM_TEXT, width)
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        draw_text(
            surface,
            fonts.small,
            "[↑↓]scroll [←→]page [End]latest",
            (x, footer_y),
            DIM_TEXT,
            width,
        )
        self.input.draw(surface, fonts, pygame.Rect(x, input_top, max(0, width), INPUT_HEIGHT))
        surface.set_clip(clip)
