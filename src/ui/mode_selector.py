"""Memory-mode dropdown for a simulation that has not started."""

import pygame

from src.ui.theme import BORDER, DIM_TEXT, HIGHLIGHT, PANEL, TEXT, draw_panel, draw_text

MODES = ("No cache", "Cache", "MSI", "MESI", "MOESI")
ROW_HEIGHT = 28  # 每個選項的高度
ARROW_WIDTH = 26


def current_mode(config) -> str:
    if not config.use_cache:
        return "No cache"
    return "Cache" if config.protocol == "NONE" else config.protocol


class ModeSelector:
    def __init__(self):
        self.button = pygame.Rect(170, 12, 210, ROW_HEIGHT)
        self.opened = False
        self.selected = 0

    @property
    def arrow_button(self):
        return pygame.Rect(
            self.button.right - ARROW_WIDTH - 2,
            self.button.top + 2,
            ARROW_WIDTH,
            self.button.height - 4,
        )

    def toggle(self, current: str):
        self.opened = not self.opened
        self.selected = MODES.index(current)

    def option_rect(self, index: int):
        return pygame.Rect(
            self.button.left, self.button.bottom + index * ROW_HEIGHT, self.button.width, ROW_HEIGHT
        )

    def click(self, position, enabled: bool, current: str) -> str | None:
        if not enabled:
            self.opened = False
            return None
        if self.button.collidepoint(position):
            self.toggle(current)
            return None
        if self.opened:
            self.opened = False
            for index, mode in enumerate(MODES):
                if self.option_rect(index).collidepoint(position):
                    return mode
        return None

    def key(self, key: int) -> str | None:
        if key == pygame.K_UP:
            self.selected = (self.selected - 1) % len(MODES)
        elif key == pygame.K_DOWN:
            self.selected = (self.selected + 1) % len(MODES)
        elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            self.opened = False
            return MODES[self.selected]
        elif key == pygame.K_ESCAPE:
            self.opened = False
        return None

    def draw(self, surface, fonts, current: str, enabled: bool):
        draw_panel(surface, self.button, selected=enabled)
        arrow = self.arrow_button
        pygame.draw.rect(surface, BORDER, arrow)
        label = current if enabled else f"{current}  [locked]"
        draw_text(
            surface,
            fonts.text,
            label,
            self.button.move(8, 4).topleft,
            TEXT if enabled else DIM_TEXT,
            arrow.left - self.button.left - 16,
        )
        glyph = fonts.text.render("v", True, TEXT if enabled else DIM_TEXT)
        surface.blit(glyph, glyph.get_rect(center=arrow.center))
        if not self.opened or not enabled:
            return
        for index, mode in enumerate(MODES):
            rect = self.option_rect(index)
            pygame.draw.rect(surface, BORDER if index == self.selected else PANEL, rect)
            label = "Cache (no coherence)" if mode == "Cache" else mode
            draw_text(
                surface,
                fonts.text,
                label,
                rect.move(8, 4).topleft,
                HIGHLIGHT if mode == current else TEXT,
                rect.width - 16,
            )
        footer = self.option_rect(len(MODES))
        draw_panel(surface, footer)
        draw_text(
            surface,
            fonts.small,
            "R: reset to switch",
            footer.move(8, 5).topleft,
            DIM_TEXT,
            footer.width - 16,
        )
