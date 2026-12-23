"""Hart-selectable stdin editor with independent drafts for waiting Harts."""

import pygame

from src.ui.launcher_widgets import Entry, Value
from src.ui.theme import (
    BORDER,
    DIM_TEXT,
    HIGHLIGHT,
    PANEL,
    draw_text,
    hart_color,
)

INPUT_HEIGHT = 53
MAX_INPUT_CHARS = 4096


class TerminalInput:
    def __init__(self, console):
        self.entry = Entry(Value())
        self.entry.max_length = MAX_INPUT_CHARS
        self.console = console
        self.target = None
        self.text = ""
        self.cursor = 0
        self.editing = False
        self.selected_all = False
        self.field = pygame.Rect(0, 0, 0, 0)
        self.send = self.field.copy()
        self.selector = self.field.copy()
        self.opened = False
        self.menu_index = 0
        self.drafts = {}

    @property
    def text(self):
        return self.entry.variable.get()

    @text.setter
    def text(self, value):
        self.entry.variable.set(value)

    @property
    def cursor(self):
        return self.entry.cursor

    @cursor.setter
    def cursor(self, value):
        self.entry.cursor = value

    @property
    def selected_all(self):
        return bool(self.text) and sorted((self.entry.anchor, self.cursor)) == [0, len(self.text)]

    @selected_all.setter
    def selected_all(self, value):
        if value:
            self.entry.anchor, self.cursor = 0, len(self.text)
        else:
            self.entry.anchor = self.cursor

    def candidates(self):
        return sorted(hart for hart, waiting in self.console.waiting_for_input.items() if waiting)

    def sync(self, target=None):
        candidates = self.candidates()
        if target not in candidates:
            target = self.target if self.target in candidates else next(iter(candidates), None)
        if target != self.target:
            if self.target in candidates:
                self.drafts[self.target] = (self.text, self.cursor)
            self.text, self.cursor = self.drafts.pop(target, ("", 0))
            self.selected_all = False
            self.target = target
            if target is None:
                self.blur()
        self.drafts = {hart: draft for hart, draft in self.drafts.items() if hart in candidates}
        if len(candidates) < 2:
            self.opened = False
        self.menu_index = min(self.menu_index, max(0, len(candidates) - 1))

    def blur(self):
        if self.editing:
            pygame.key.stop_text_input()
        self.editing = False
        self.entry.dragging = False
        self.selected_all = False
        self.opened = False

    def reset(self):
        self.blur()
        self.target = None
        self.text = ""
        self.cursor = 0
        self.drafts.clear()

    def option_rects(self):
        candidates = self.candidates()
        return [
            (
                hart,
                pygame.Rect(
                    self.selector.x,
                    self.selector.y - (len(candidates) - i) * 24,
                    self.selector.w,
                    24,
                ),
            )
            for i, hart in enumerate(candidates)
        ]

    def select_target(self, hart_id):
        if self.console.waiting_for_input.get(hart_id):
            self.sync(hart_id)
            self.opened = False
            self.begin_edit()

    def begin_edit(self):
        self.editing = True
        pygame.key.start_text_input()
        pygame.key.set_text_input_rect(self.field)

    def click(self, position):
        self.sync()
        if self.opened:
            for hart, area in self.option_rects():
                if area.collidepoint(position):
                    self.select_target(hart)
                    return True
        if self.selector.collidepoint(position):
            was_open = self.opened
            self.blur()
            candidates = self.candidates()
            self.opened = not was_open and len(candidates) > 1
            self.menu_index = candidates.index(self.target) if self.target in candidates else 0
            return True
        self.opened = False
        if self.target is not None:
            if self.field.collidepoint(position):
                self.begin_edit()
                self.entry.place(position)
                return True
            if self.send.collidepoint(position):
                self.submit()
                return True
        self.blur()
        return False

    def input_text(self, text):
        if not self.editing or self.target is None:
            return
        text = "".join(c for c in text if c.isprintable())
        self.entry.insert(text)

    def handle_key(self, key, modifiers=0):
        if self.opened:
            self.sync()
            candidates = self.candidates()
            if key in (pygame.K_ESCAPE, pygame.K_TAB):
                self.opened = False
            elif key in (pygame.K_UP, pygame.K_DOWN) and candidates:
                self.menu_index = (self.menu_index + (1 if key == pygame.K_DOWN else -1)) % len(
                    candidates
                )
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER) and candidates:
                self.select_target(candidates[self.menu_index])
            return True
        if not self.editing:
            return False
        if key == pygame.K_ESCAPE:
            self.blur()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.submit()
        else:
            self.entry.key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=modifiers))
        return True  # Never let typing trigger simulator shortcuts.

    def submit(self):
        self.sync()
        if self.target is None:
            return
        hart_id = self.target
        self.console.submit_input_line(hart_id, self.text)
        self.text, self.cursor = "", 0
        self.entry.anchor = 0
        self.sync()

    def draw(self, surface, fonts, rect):
        x, y, width = rect.x, rect.y, max(0, rect.w)
        pygame.draw.line(surface, BORDER, (x, y), (rect.right, y))
        color = DIM_TEXT if self.target is None else hart_color(self.target)
        draw_text(surface, fonts.small, "Hart", (x, y + 5), DIM_TEXT, width)
        self.selector = pygame.Rect(x + min(72, width), y + 2, max(0, min(160, width - 72)), 22)
        pygame.draw.rect(surface, BORDER, self.selector, 1)
        arrow = pygame.Rect(
            max(self.selector.x, self.selector.right - 22),
            self.selector.y,
            min(22, self.selector.w),
            self.selector.h,
        )
        pygame.draw.rect(surface, BORDER, arrow)
        label = "No Hart waiting" if self.target is None else f"H{self.target}"
        draw_text(
            surface,
            fonts.small,
            label,
            (self.selector.x + 5, self.selector.y + 3),
            color,
            self.selector.w - 28,
        )
        draw_text(surface, fonts.small, "v", (arrow.x + 6, arrow.y + 3), DIM_TEXT, arrow.w - 6)
        button = min(60, width // 4)
        self.field = pygame.Rect(x, y + 25, max(0, width - button - 4), 28)
        self.send = pygame.Rect(self.field.right + 4, self.field.y, button, 28)
        pygame.draw.rect(surface, BORDER, self.send, 1)
        draw_text(
            surface,
            fonts.small,
            "Enter",
            (self.send.x + 4, self.send.y + 5),
            color,
            self.send.w - 8,
        )
        pygame.draw.rect(surface, HIGHLIGHT if self.editing else BORDER, self.field, 1)
        text = self.text if self.text or self.editing else "Click to type..."
        prefix = self.text[: self.cursor]
        while prefix and fonts.small.size(prefix)[0] > self.field.w - 16:
            prefix = prefix[1:]
        start = self.cursor - len(prefix)
        self.entry.font = fonts.small
        self.entry.origin = (x + 5 - fonts.small.size(self.text[:start])[0], self.field.y + 5)
        if self.editing and self.entry.anchor != self.cursor:
            first, last = sorted((self.entry.anchor, self.cursor))
            left = self.entry.origin[0] + fonts.small.size(self.text[:first])[0]
            area = pygame.Rect(
                left, self.field.y + 4, fonts.small.size(self.text[first:last])[0], 20
            )
            pygame.draw.rect(surface, BORDER, area.clip(self.field.inflate(-4, -4)))
        draw_text(
            surface, fonts.small, text[start:], (x + 5, self.field.y + 5), color, self.field.w - 10
        )
        if self.editing:
            caret_x = x + 5 + fonts.small.size(prefix)[0]
            pygame.draw.line(
                surface, color, (caret_x, self.field.y + 4), (caret_x, self.field.bottom - 4)
            )
        if self.opened:
            for i, (hart, area) in enumerate(self.option_rects()):
                pygame.draw.rect(surface, BORDER if i == self.menu_index else PANEL, area)
                pygame.draw.rect(surface, BORDER, area, 1)
                draw_text(
                    surface,
                    fonts.small,
                    f"H{hart}",
                    (area.x + 5, area.y + 4),
                    hart_color(hart),
                    area.w - 10,
                )
