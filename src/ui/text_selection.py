"""Selection over visible text only; no access to simulator state or storage."""

from contextlib import contextmanager
from dataclasses import dataclass

import pygame

_capture = None
SELECTION_BG = (55, 100, 160)
SELECTION_FG = (255, 255, 255)


class ScaledFont:
    """Selection geometry for the already-rendered, scaled architecture diagram."""

    def __init__(self, font, scale):
        self.font, self.scale = font, scale

    def size(self, text):
        width, height = self.font.size(text)
        return round(width * self.scale), max(1, round(height * self.scale))

    def render(self, text, antialias, color):
        return pygame.transform.smoothscale(
            self.font.render(text, antialias, color), self.size(text)
        )


def copy_text(text):
    if text:
        try:
            pygame.scrap.put_text(text)
        except pygame.error:
            pass


def paste_text():
    try:
        return pygame.scrap.get_text() or ""
    except pygame.error:
        return ""


def character_at(font, text, x):
    """Nearest character boundary, without measuring every prefix of long lines."""
    low, high = 0, len(text)
    while low < high:
        middle = (low + high) // 2
        if font.size(text[:middle])[0] < x:
            low = middle + 1
        else:
            high = middle
    return min((max(0, low - 1), low), key=lambda i: abs(font.size(text[:i])[0] - x))


@dataclass
class TextRun:
    text: str
    font: object
    pos: tuple
    clip: tuple

    @property
    def rect(self):
        return pygame.Rect(self.pos, self.font.size(self.text)).clip(self.clip)

    def index(self, x):
        return character_at(self.font, self.text, x - self.pos[0])

    @property
    def signature(self):
        return self.text, self.pos, self.clip, self.font.size(self.text)


def record_text(surface, font, text, position):
    if _capture is not None and _capture.surface is surface:
        _capture.record(surface, font, text, position)


class TextSelection:
    readonly = True

    def selection_text(self):
        return self.text()

    def copy_selection(self):
        copy_text(self.text())

    def cut_selection(self):
        pass

    def paste_clipboard(self):
        pass

    def __init__(self):
        self.runs = []
        self.pending = []
        self.surface = None
        self.clear()

    def clear(self):
        self.scope = None
        self.selected_runs = []
        self.anchor = self.cursor = (0, 0)
        self.dragging = False

    def begin(self, surface):
        self.surface = surface
        self.pending = []

    def record(self, surface, font, text, position):
        if not text:
            return
        clip = surface.get_clip()
        bounds = pygame.Rect(position, font.size(text))
        if not clip.colliderect(bounds):
            return
        # Keep only visible characters; never copy content hidden by clipping.
        start = 0 if bounds.left >= clip.left else character_at(font, text, clip.left - bounds.x)
        end = (
            len(text)
            if bounds.right <= clip.right
            else character_at(font, text, clip.right - bounds.x)
        )
        pos = (bounds.x + font.size(text[:start])[0], bounds.y)
        if start < end:
            self.pending.append(TextRun(text[start:end], font, pos, tuple(clip)))

    @contextmanager
    def capture(self, surface):
        global _capture
        previous = _capture
        self.begin(surface)
        _capture = self
        try:
            yield
        finally:
            _capture = previous
            self.finish(surface)

    def finish(self, surface):
        self.runs = self.pending
        if self.scope is not None:
            current = self._scope_runs(self.scope)
            if [r.signature for r in current] != [r.signature for r in self.selected_runs]:
                self.clear()  # Scrolling/resizing/live updates must not leave stale highlights.
        clip = surface.get_clip()
        for run, start, end in self.parts():
            surface.set_clip(pygame.Rect(run.clip).clip(clip))
            x = run.pos[0] + run.font.size(run.text[:start])[0]
            text = run.text[start:end]
            rect = pygame.Rect((x, run.pos[1]), run.font.size(text))
            pygame.draw.rect(surface, SELECTION_BG, rect)
            surface.blit(run.font.render(text, True, SELECTION_FG), rect)
        surface.set_clip(clip)

    def _scope_runs(self, scope):
        return sorted((r for r in self.runs if r.clip == scope), key=lambda r: (r.pos[1], r.pos[0]))

    def mouse_down(self, pos):
        self.clear()
        hit = next((r for r in reversed(self.runs) if r.rect.collidepoint(pos)), None)
        if hit is None:
            return False
        self.scope = hit.clip
        self.selected_runs = self._scope_runs(self.scope)
        self.anchor = self.cursor = (self.selected_runs.index(hit), hit.index(pos[0]))
        self.dragging = True
        return True

    def mouse_move(self, pos):
        if not self.dragging:
            return False
        row = min(
            enumerate(self.selected_runs),
            key=lambda item: (
                abs(item[1].rect.centery - pos[1]),
                max(item[1].rect.left - pos[0], 0, pos[0] - item[1].rect.right),
            ),
        )
        self.cursor = (row[0], row[1].index(pos[0]))
        return True

    def mouse_up(self, pos):
        dragging = self.mouse_move(pos)
        self.dragging = False
        return dragging

    def parts(self):
        first, last = sorted((self.anchor, self.cursor))
        if first == last:
            return
        for i in range(first[0], last[0] + 1):
            run = self.selected_runs[i]
            start = first[1] if i == first[0] else 0
            end = last[1] if i == last[0] else len(run.text)
            if end > start:
                yield run, start, end

    def text(self):
        result, previous = "", None
        for run, start, end in self.parts():
            if previous:
                result += " " if run.pos[1] == previous.pos[1] else "\n"
            result += run.text[start:end]
            previous = run
        return result

    def key(self, key, modifiers):
        if modifiers & pygame.KMOD_CTRL and key in (pygame.K_a, pygame.K_c, pygame.K_x, pygame.K_v):
            if key == pygame.K_c:
                copy_text(self.text())
            elif key == pygame.K_a and self.selected_runs:
                self.anchor = (0, 0)
                self.cursor = (len(self.selected_runs) - 1, len(self.selected_runs[-1].text))
            return True  # Read-only text never interprets paste as a simulator shortcut.
        if key == pygame.K_ESCAPE and self.scope is not None:
            self.clear()
            return True
        return False

    def handle(self, event):
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            return self.mouse_down(event.pos)
        if event.type == pygame.MOUSEMOTION:
            return self.mouse_move(event.pos)
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            return self.mouse_up(event.pos)
        if event.type == pygame.KEYDOWN:
            return self.key(event.key, event.dict.get("mod", 0))
        if event.type == pygame.WINDOWFOCUSLOST:
            self.dragging = False
        return False
