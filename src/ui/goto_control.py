"""Address/set viewport positioning; never searches or reads machine storage."""

from weakref import WeakMethod

import pygame

from src.ui.launcher_widgets import Entry, Value
from src.ui.theme import BORDER, ERROR_TEXT, HIGHLIGHT, LINE_HEIGHT, PANEL, TEXT, draw_text

GOTO_HEIGHT = 24


class GoToControl:
    def __init__(self, navigate, *, mode="Address"):
        # Panels own this control: do not retain the panel through a bound callback.
        self._navigate = WeakMethod(navigate) if getattr(navigate, "__self__", None) else navigate
        self.mode = mode
        self.value = Value()
        self.entry = Entry(self.value)
        self.entry.max_length = 64
        self.editing = False
        self.error = ""
        self.selector = self.field = self.button = pygame.Rect(0, 0, 0, 0)

    @property
    def focused(self):
        return self.editing

    def blur(self):
        if self.editing:
            pygame.key.stop_text_input()
        self.editing = False
        self.entry.dragging = False

    def reset(self):
        self.blur()
        self.value.set("")
        self.entry.cursor = self.entry.anchor = self.entry.offset = 0
        self.error = ""

    def hit(self, position):
        return any(rect.collidepoint(position) for rect in (self.selector, self.field, self.button))

    def click(self, position):
        if self.field.collidepoint(position):
            self.editing = True
            self.entry.cursor, self.entry.anchor = len(self.value.get()), 0
            self.entry.place(position)
            pygame.key.start_text_input()
            pygame.key.set_text_input_rect(self.field)
        elif self.button.collidepoint(position):
            self.submit()

    def input_text(self, text):
        if self.editing:
            self.entry.insert("".join(c for c in text if c.isprintable())[:64])
            self.value.set(self.value.get()[:64])
            self.entry.cursor = self.entry.anchor = min(self.entry.cursor, 64)
            self.error = ""

    def handle_key(self, key, modifiers=0):
        if not self.editing:
            return False
        if key in (pygame.K_ESCAPE, pygame.K_TAB):
            self.blur()
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.submit()
        else:
            self.entry.key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=modifiers))
            self.value.set(self.value.get()[:64])
            self.entry.cursor = min(self.entry.cursor, len(self.value.get()))
            self.entry.anchor = min(self.entry.anchor, len(self.value.get()))
            self.error = ""
        return True

    def submit(self):
        raw = self.value.get().strip()
        try:
            if not raw or raw.startswith(("-", "+")):
                raise ValueError
            if self.mode == "Set" and any(c not in "0123456789" for c in raw):
                raise ValueError
            value = int(raw, 16 if self.mode == "Address" else 10)
        except ValueError:
            self.error = "Invalid hex address" if self.mode == "Address" else "Invalid decimal set"
            return
        try:
            navigate = (
                self._navigate() if isinstance(self._navigate, WeakMethod) else self._navigate
            )
            if navigate is None:
                return
            navigate(self.mode, value)
        except ValueError as error:
            self.error = str(error)
        else:
            self.error = ""
            self.blur()

    def draw(self, surface, fonts, rect):
        label_w = fonts.small.size(self.mode)[0] + 12
        button_text = fonts.small.render("Go", True, TEXT)
        button_w = max(60, button_text.get_width() + 16)
        if rect.w < label_w + button_w + 40 or not surface.get_clip().contains(rect):
            self.selector = self.field = self.button = pygame.Rect(0, 0, 0, 0)
            self.blur()
            return
        self.selector = pygame.Rect(rect.x, rect.y, label_w, 24)
        self.button = pygame.Rect(rect.right - button_w, rect.y, button_w, 24)
        self.field = pygame.Rect(
            self.selector.right + 4, rect.y, max(0, self.button.left - self.selector.right - 8), 24
        )
        pygame.draw.rect(surface, PANEL, rect)
        pygame.draw.rect(surface, BORDER, self.selector, 1)
        draw_text(
            surface,
            fonts.small,
            self.mode,
            (rect.x + 4, rect.y + 3),
            TEXT,
            label_w - 8,
        )
        pygame.draw.rect(
            surface,
            ERROR_TEXT if self.error else HIGHLIGHT if self.editing else BORDER,
            self.field,
            1,
        )
        value = self.value.get()
        self.entry.cursor = min(self.entry.cursor, len(value))
        offset = min(self.entry.offset, self.entry.cursor)
        while (
            offset < self.entry.cursor
            and fonts.small.size(value[offset : self.entry.cursor])[0] > self.field.w - 12
        ):
            offset += 1
        self.entry.offset = offset
        self.entry.font = fonts.small
        self.entry.origin = (self.field.x + 5 - fonts.small.size(value[:offset])[0], rect.y + 3)
        if self.editing and self.entry.anchor != self.entry.cursor:
            start, end = sorted((self.entry.anchor, self.entry.cursor))
            left = self.entry.origin[0] + fonts.small.size(value[:start])[0]
            selected = pygame.Rect(left, rect.y + 3, fonts.small.size(value[start:end])[0], 18)
            pygame.draw.rect(surface, BORDER, selected.clip(self.field.inflate(-4, -4)))
        draw_text(
            surface,
            fonts.small,
            value[offset:],
            (self.field.x + 5, rect.y + 3),
            TEXT,
            self.field.w - 10,
        )
        if self.editing and self.field.w > 12:
            cursor_x = self.field.x + 5 + fonts.small.size(value[offset : self.entry.cursor])[0]
            pygame.draw.line(surface, HIGHLIGHT, (cursor_x, rect.y + 4), (cursor_x, rect.y + 19))
        pygame.draw.rect(surface, BORDER, self.button, 1)
        surface.blit(button_text, button_text.get_rect(center=self.button.center))
        # Temporarily replace the panel's shortcut row, keeping input geometry fixed.
        error_rect = pygame.Rect(rect.x, rect.y - LINE_HEIGHT, rect.w, LINE_HEIGHT)
        if self.error and surface.get_clip().contains(error_rect):
            pygame.draw.rect(surface, PANEL, error_rect)
            draw_text(
                surface,
                fonts.small,
                self.error,
                error_rect.topleft,
                ERROR_TEXT,
                error_rect.w,
            )
