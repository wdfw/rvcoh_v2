"""Shared Cut / Copy / Paste context menu for editors and read-only text."""

import pygame

from src.ui.text_selection import paste_text


class EditMenu:
    labels = ("Cut     Ctrl+X", "Copy    Ctrl+C", "Paste   Ctrl+V")

    def __init__(self):
        self.target = None
        self.position = (0, 0)
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.enabled = (False, False, False)
        self.index = None
        self.pointer = (0, 0)
        self.keyboard_navigation = False
        self.bounds = None
        self.size = (160, 84)
        self.font = None

    @property
    def opened(self):
        return self.target is not None

    def open(self, position, target):
        self.target, self.position = target, position
        self.pointer = position
        self.keyboard_navigation = False
        target.dragging = False
        selected = bool(target.selection_text())
        self.enabled = (
            selected and not target.readonly,
            selected,
            not target.readonly and bool(paste_text()),
        )
        self._layout()

    def _layout(self):
        self.rect = pygame.Rect(self.position, self.size)
        if self.bounds is not None:
            self.rect.clamp_ip(self.bounds)
        if not self.keyboard_navigation:
            self.index = self._row_at(self.pointer)

    def _row_at(self, position):
        if self.rect.collidepoint(position):
            return min(2, (position[1] - self.rect.y) // 28)
        return None

    def close(self):
        self.target = None
        self.index = None

    def activate(self, index):
        if index is not None and self.enabled[index]:
            (self.target.cut_selection, self.target.copy_selection, self.target.paste_clipboard)[
                index
            ]()
            self.close()

    def handle(self, event):
        if not self.opened:
            return False
        if event.type == pygame.WINDOWFOCUSLOST:
            self.close()
        elif event.type == pygame.WINDOWLEAVE:
            self.pointer = (-1, -1)
            self.keyboard_navigation = False
            self.index = None
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1 and self.rect.collidepoint(event.pos):
                self.activate(self._row_at(event.pos))
            else:
                self.close()
            return True
        elif event.type == pygame.MOUSEMOTION:
            self.pointer = event.pos
            self.keyboard_navigation = False
            self.index = self._row_at(event.pos)
            return True
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
            elif event.key in (pygame.K_DOWN, pygame.K_UP):
                self.keyboard_navigation = True
                direction = 1 if event.key == pygame.K_DOWN else -1
                index = self.index if self.index is not None else (-1 if direction == 1 else 0)
                self.index = None
                for step in range(1, 4):
                    candidate = (index + step * direction) % 3
                    if self.enabled[candidate]:
                        self.index = candidate
                        break
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.activate(self.index)
            elif event.dict.get("mod", 0) & pygame.KMOD_CTRL:
                action = {pygame.K_x: 0, pygame.K_c: 1, pygame.K_v: 2}.get(event.key)
                if action is not None:
                    self.activate(action)
            return True
        return event.type in (
            pygame.MOUSEMOTION,
            pygame.MOUSEBUTTONUP,
            pygame.TEXTINPUT,
            pygame.MOUSEWHEEL,
        )

    def draw(self, surface, font):
        # Cache geometry even while closed, so events arriving before the next
        # draw use the new menu's bounds instead of the previous opening's rect.
        self.bounds = surface.get_rect()
        if font is not self.font:
            self.font = font
            self.size = (max(font.size(text)[0] for text in self.labels) + 24, 84)
        if not self.opened:
            return
        selected = bool(self.target.selection_text())
        self.enabled = (selected and not self.target.readonly, selected, self.enabled[2])
        self._layout()
        clip = surface.get_clip()
        surface.set_clip(None)
        pygame.draw.rect(surface, (245, 245, 245), self.rect)
        for i, label in enumerate(self.labels):
            row = pygame.Rect(self.rect.x, self.rect.y + i * 28, self.rect.w, 28)
            if i == self.index and self.enabled[i]:
                pygame.draw.rect(surface, (213, 229, 245), row)
            color = (35, 45, 55) if self.enabled[i] else (180, 180, 180)
            surface.blit(font.render(label, True, color), (row.x + 12, row.y + 5))
        pygame.draw.rect(surface, (150, 150, 150), self.rect, 1)
        surface.set_clip(clip)
