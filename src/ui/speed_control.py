"""Editable cycles-per-second limit and a bounded wall-clock cycle budget."""

from fractions import Fraction
from math import isfinite

import pygame

from src.ui.launcher_widgets import Entry, Value
from src.ui.theme import BORDER, FRAMES_PER_SECOND, HIGHLIGHT, draw_panel, draw_text

MIN_SPEED = 0.1  # 每秒 cycle 下限
MAX_SPEED = 1000.0  # 每秒 cycle 上限
DEFAULT_SPEED = 100.0  # Default cycles per second


class SpeedControl:
    def __init__(self):
        self.entry = Entry(Value())
        self.entry.max_length = 64
        self.value = DEFAULT_SPEED
        self.rect = pygame.Rect(494, 12, 86, 28)
        self.editing = False
        self.text = ""
        self.selected_all = False
        self.reset_clock()

    @property
    def text(self):
        return self.entry.variable.get()

    @text.setter
    def text(self, value):
        self.entry.variable.set(value)

    @property
    def selected_all(self):
        return bool(self.text) and sorted((self.entry.anchor, self.entry.cursor)) == [
            0,
            len(self.text),
        ]

    @selected_all.setter
    def selected_all(self, value):
        if value:
            self.entry.anchor, self.entry.cursor = 0, len(self.text)
        else:
            self.entry.anchor = self.entry.cursor

    def reset_clock(self):
        self.last_update = pygame.time.get_ticks()
        self.credit = Fraction(0)

    def set_value(self, value):
        if not isfinite(value):
            raise ValueError("speed must be a finite number")
        self.value = min(MAX_SPEED, max(MIN_SPEED, round(value, 1)))
        self.reset_clock()

    def change(self, direction):
        amount = 0.1 if self.value < 1 or (self.value == 1 and direction < 0) else 1
        self.set_value(self.value + direction * amount)

    def cycles_due(self, now):
        elapsed = now - self.last_update
        self.last_update = now
        rate = Fraction(str(self.value))
        capacity = 1 + rate / FRAMES_PER_SECOND
        self.credit = min(capacity, self.credit + rate * elapsed / 1000)
        cycles = int(self.credit)
        self.credit -= cycles
        return cycles

    def begin_edit(self):
        self.text = f"{self.value:.1f}"
        self.editing = self.selected_all = True
        self.entry.dragging = True
        pygame.key.start_text_input()

    def input_text(self, text):
        if self.editing and all(character in "0123456789.-+" for character in text):
            self.entry.insert(text)

    def commit(self):
        try:
            self.set_value(float(self.text))
        except ValueError:
            self.cancel_edit()
            return
        self.cancel_edit()

    def cancel_edit(self):
        self.editing = self.selected_all = False
        self.entry.dragging = False
        pygame.key.stop_text_input()

    def handle_key(self, key, modifiers=None):
        if not self.editing:
            return False
        if key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_TAB):
            self.commit()
        elif key == pygame.K_ESCAPE:
            self.cancel_edit()
        else:
            mod = pygame.key.get_mods() if modifiers is None else modifiers
            self.entry.key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod))
        return True

    def draw(self, surface, fonts):
        draw_panel(surface, self.rect, self.editing)
        self.entry.font = fonts.text
        self.entry.origin = self.rect.move(6, 4).topleft
        if self.editing and self.entry.anchor != self.entry.cursor:
            first, last = sorted((self.entry.anchor, self.entry.cursor))
            left = self.entry.origin[0] + fonts.text.size(self.text[:first])[0]
            area = pygame.Rect(left, self.rect.y + 4, fonts.text.size(self.text[first:last])[0], 20)
            pygame.draw.rect(surface, BORDER, area.clip(self.rect.inflate(-4, -4)))
        text = self.text if self.editing else f"{self.value:.1f}"
        draw_text(
            surface, fonts.text, text, self.rect.move(6, 4).topleft, HIGHLIGHT, self.rect.width - 12
        )
