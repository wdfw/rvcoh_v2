"""Small pygame form controls shared by the launcher and its file picker."""

from pathlib import Path

import pygame

BG = "#edf2f7"
TEXT = "#24364b"
MUTED = "#647a94"
BORDER = "#cdd9e5"
ACCENT = "#008697"


class Value:
    def __init__(self, value=""):
        self.set(value)

    def get(self):
        return self.value

    def set(self, value):
        self.value = str(value)


class Entry:
    def __init__(self, variable):
        self.variable = variable
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.cursor = len(variable.get())
        self.anchor = self.cursor
        self.offset = 0

    def insert(self, text):
        value = self.variable.get()
        start, end = sorted((self.cursor, self.anchor))
        text = text.replace("\r", "").replace("\n", "")
        self.variable.set(value[:start] + text + value[end:])
        self.cursor = self.anchor = start + len(text)

    def key(self, event):
        value = self.variable.get()
        self.cursor = min(self.cursor, len(value))
        self.anchor = min(self.anchor, len(value))
        mod = event.dict.get("mod", 0)
        ctrl, shift = mod & pygame.KMOD_CTRL, mod & pygame.KMOD_SHIFT
        if ctrl and event.key == pygame.K_a:
            self.anchor, self.cursor = 0, len(value)
        elif ctrl and event.key in (pygame.K_c, pygame.K_x):
            start, end = sorted((self.cursor, self.anchor))
            if start != end:
                pygame.scrap.put_text(value[start:end])
                if event.key == pygame.K_x:
                    self.insert("")
        elif ctrl and event.key == pygame.K_v:
            self.insert(pygame.scrap.get_text())
        elif event.key in (pygame.K_BACKSPACE, pygame.K_DELETE):
            if self.cursor == self.anchor:
                if event.key == pygame.K_BACKSPACE:
                    self.anchor = max(0, self.cursor - 1)
                else:
                    self.anchor = min(len(value), self.cursor + 1)
            self.insert("")
        elif event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_HOME, pygame.K_END):
            if event.key == pygame.K_HOME:
                target = 0
            elif event.key == pygame.K_END:
                target = len(value)
            else:
                direction = -1 if event.key == pygame.K_LEFT else 1
                target = max(0, min(len(value), self.cursor + direction))
                if ctrl:
                    while 0 < target < len(value) and not value[target].isspace():
                        target += direction
            self.cursor = target
            if not shift:
                self.anchor = target


class FormUI:
    """Immediate drawing with retained text editing and clipped hit regions."""

    def __init__(self):
        pygame.font.init()
        family = pygame.font.match_font("notosans,dejavusans,segoeui,arial")
        # SDL's family lookup can select Segoe UI Light on Windows.
        if family and Path(family).with_name("segoeui.ttf").is_file():
            family = str(Path(family).with_name("segoeui.ttf"))
        self.font = pygame.font.Font(family, 16)
        self.small = pygame.font.Font(family, 14)
        self.heading = pygame.font.Font(family, 20)
        self.title = pygame.font.Font(family, 32)
        self.heading.set_bold(True)
        self.title.set_bold(True)
        self.entries = {}
        self.focus = None
        self.dropdown = None
        self.hits = []
        self.visible = []
        self.commit = None
        self.pointer = (0, 0)

    def begin(self, surface):
        self.surface = surface
        self.hits = []
        self.visible = []

    def text(self, text, pos, color=TEXT, font=None, width=None):
        font = font or self.font
        text = str(text)
        if width is not None and font.size(text)[0] > width:
            while text and font.size(text + "...")[0] > width:
                text = text[:-1]
            text += "..."
        self.surface.blit(font.render(text, True, color), pos)

    def card(self, rect):
        pygame.draw.rect(self.surface, "white", rect, border_radius=8)

    def hit(self, rect, callback):
        clipped = pygame.Rect(rect).clip(self.surface.get_clip())
        if clipped.width and clipped.height:
            self.hits.append((clipped, callback))

    def button(self, label, rect, callback, *, primary=False, selected=False, enabled=True):
        rect = pygame.Rect(rect)
        fill = ACCENT if primary or selected else "#f3f7fa"
        if not enabled:
            fill = "#e0e6ec"
        pygame.draw.rect(self.surface, fill, rect, border_radius=5)
        pygame.draw.rect(self.surface, BORDER, rect, 1, border_radius=5)
        color = "white" if (primary or selected) and enabled else TEXT if enabled else MUTED
        image = self.font.render(label, True, color)
        self.surface.blit(image, image.get_rect(center=rect.center))
        if enabled:
            self.hit(rect, callback)

    def field(self, variable, rect, choices=()):
        entry = self.entries.setdefault(variable, Entry(variable))
        entry.rect = rect = pygame.Rect(rect)
        pygame.draw.rect(self.surface, "white", rect, border_radius=4)
        pygame.draw.rect(
            self.surface, ACCENT if entry is self.focus else BORDER, rect, 2, border_radius=4
        )
        old_clip = self.surface.get_clip()
        inside = rect.inflate(-16, -6)
        if choices:
            inside.width -= 22
        self.surface.set_clip(inside.clip(old_clip))
        value = variable.get()
        entry.cursor = min(entry.cursor, len(value))
        entry.anchor = min(entry.anchor, len(value))
        caret = self.font.size(value[: entry.cursor])[0]
        if entry is self.focus:
            entry.offset = max(0, min(entry.offset, caret))
            entry.offset = max(entry.offset, caret - inside.width + 2)
            start, end = sorted((entry.cursor, entry.anchor))
            left = self.font.size(value[:start])[0]
            right = self.font.size(value[:end])[0]
            pygame.draw.rect(
                self.surface,
                "#cee9ed",
                (inside.x + left - entry.offset, inside.y, right - left, inside.h),
            )
        self.text(value, (inside.x - entry.offset, rect.y + 7))
        if entry is self.focus:
            x = inside.x + caret - entry.offset
            pygame.draw.line(self.surface, ACCENT, (x, rect.y + 7), (x, rect.bottom - 7))
            if pygame.display.get_init():
                pygame.key.set_text_input_rect(rect)
        self.surface.set_clip(old_clip)
        self.visible.append(entry)
        self.hit(rect, lambda: self.place_cursor(entry))
        if choices:
            arrow = pygame.Rect(rect.right - 28, rect.y, 28, rect.h)
            self.text("v", (arrow.x + 9, arrow.y + 7), MUTED)
            self.hit(arrow, lambda: self.open_choices(entry, choices))
        return entry

    def tabs(self, items, selected, rect, on_select):
        """Connected page tabs: the active tab opens into the content below."""
        rect = pygame.Rect(rect)
        pygame.draw.rect(self.surface, "#e3eaf1", rect)
        pygame.draw.line(self.surface, BORDER, rect.bottomleft, (rect.right - 1, rect.bottom), 1)
        x = rect.x
        tabs = {}
        for key, label in items:
            width = max(96, self.font.size(label)[0] + 36)
            tab = pygame.Rect(x, rect.y, width, rect.h)
            active = key == selected
            fill = "white" if active else "#e3eaf1"
            pygame.draw.rect(self.surface, fill, tab)
            pygame.draw.rect(self.surface, BORDER, tab, 1)
            if active:
                pygame.draw.line(
                    self.surface, ACCENT, (tab.x + 1, tab.y), (tab.right - 2, tab.y), 2
                )
                pygame.draw.line(
                    self.surface,
                    "white",
                    (tab.x + 1, tab.bottom - 1),
                    (tab.right - 2, tab.bottom - 1),
                    2,
                )
            image = self.font.render(label, True, TEXT if active else MUTED)
            self.surface.blit(image, image.get_rect(center=tab.center))
            self.hit(tab, lambda value=key: on_select(value))
            tabs[key] = tab
            x += width
        return tabs

    def open_choices(self, entry, choices):
        self.select(entry)
        self.dropdown = (entry, choices)

    def place_cursor(self, entry):
        self.dropdown = None
        self.select(entry)
        x = self.pointer[0] - entry.rect.x - 8 + entry.offset
        value = entry.variable.get()
        entry.cursor = min(
            range(len(value) + 1), key=lambda index: abs(self.font.size(value[:index])[0] - x)
        )
        entry.anchor = entry.cursor

    def draw_choices(self):
        if not self.dropdown:
            return
        entry, choices = self.dropdown
        height = 32 * len(choices)
        y = entry.rect.bottom
        if y + height > self.surface.get_height():
            y = entry.rect.top - height
        for index, value in enumerate(choices):
            rect = pygame.Rect(entry.rect.x, y + index * 32, entry.rect.w, 32)
            self.button(str(value), rect, lambda v=value: self.choose(v))

    def choose(self, value):
        entry, _ = self.dropdown
        entry.variable.set(value)
        entry.cursor = entry.anchor = len(str(value))
        self.dropdown = None

    def select(self, entry):
        previous = self.focus
        self.focus = entry
        if previous is not entry and previous and self.commit:
            self.commit(previous.variable)
        if entry:
            entry.cursor = entry.anchor = len(entry.variable.get())
            pygame.key.start_text_input()
        else:
            pygame.key.stop_text_input()

    def handle(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            hits = self.hits[:]
            self.pointer = event.pos
            for rect, callback in reversed(hits):
                if rect.collidepoint(event.pos):
                    # Buttons commit the previous field before executing their action.
                    if not any(e.rect.collidepoint(event.pos) for e in self.visible):
                        self.select(None)
                    callback()
                    return True
            self.dropdown = None
            self.select(None)
        elif event.type == pygame.TEXTINPUT and self.focus:
            self.focus.insert(event.text)
            return True
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.dropdown = None
                self.select(None)
                return True
            if event.key == pygame.K_TAB and self.visible:
                index = self.visible.index(self.focus) if self.focus in self.visible else -1
                direction = -1 if event.dict.get("mod", 0) & pygame.KMOD_SHIFT else 1
                self.select(self.visible[(index + direction) % len(self.visible)])
                return True
            if self.focus:
                if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    self.select(None)
                else:
                    self.focus.key(event)
                return True
        return False


def wrapped_lines(text, font, width):
    """Wrap diagnostics without dropping long paths or compiler messages."""
    lines = []
    for paragraph in text.splitlines():
        remaining = paragraph
        while remaining and font.size(remaining)[0] > width:
            end = max(1, min(len(remaining), width // max(1, font.size("M")[0])))
            while end < len(remaining) and font.size(remaining[: end + 1])[0] <= width:
                end += 1
            lines.append(remaining[:end])
            remaining = remaining[end:]
        lines.append(remaining)
    return lines
