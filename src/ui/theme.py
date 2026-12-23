"""Window geometry, fonts and shared rendering helpers."""

import pygame

from src.config import DISPLAY_CONFIG
from src.ui.text_selection import record_text

WINDOW_SIZE = (1280, 720)  # 與原版主視窗相同
FRAMES_PER_SECOND = 30  # 畫面更新率，不是模擬 clock
BACKGROUND = (22, 24, 30)
PANEL = (34, 37, 46)
BORDER = (72, 77, 92)
TEXT = (232, 232, 232)
DIM_TEXT = (140, 145, 160)
HIGHLIGHT = (250, 210, 80)
ERROR_TEXT = (255, 120, 120)
HART_COLORS = ((240, 195, 85), (100, 190, 235), (155, 210, 125), (200, 150, 225))
PC_TEXT = (22, 24, 30)
HART_RUNNING = (120, 200, 120)  # 原版 UI：正常執行
HART_IDLE = (100, 225, 235)  # Bright cyan, distinct from memory access green.
HART_STAGE_COLORS = {
    "FETCH": (100, 190, 235),
    "DECODE": (200, 150, 225),
    "EXECUTE": (250, 210, 80),
    "MEMORY_ACCESS": (120, 200, 120),
    "WRITE_BACK": (245, 160, 110),
}
HART_WAIT = (235, 175, 60)  # 原版 UI：Bus／Memory 等待
HART_MISS = (240, 90, 90)  # 原版 UI：Cache miss
HART_UPGRADE = (240, 150, 70)  # 原版 UI：等待寫入權限
HART_EXITED = (140, 145, 160)  # 原版 UI：Hart 已結束
MISS_ROW = (95, 35, 40)  # 原版 UI：Cache miss 背景
HIT_ROW = (35, 80, 45)  # Cache hit background
PADDING = 8
LINE_HEIGHT = 18
FONT_NAMES = "consolas,dejavusansmono,menlo,couriernew"


class Fonts:
    def __init__(self):
        self.small = pygame.font.SysFont(FONT_NAMES, 14)
        self.text = pygame.font.SysFont(FONT_NAMES, 16)
        self.title = pygame.font.SysFont(FONT_NAMES, 20, bold=True)


def hart_color(hart_id):
    return HART_COLORS[hart_id % len(HART_COLORS)]


def draw_pc_background(surface, rect, hart_ids):
    """Share a current-PC row horizontally between its Hart colors."""
    ids = sorted(set(hart_ids))
    for index, hart_id in enumerate(ids):
        left = rect.left + rect.w * index // len(ids)
        right = rect.left + rect.w * (index + 1) // len(ids)
        pygame.draw.rect(surface, hart_color(hart_id), (left, rect.y, right - left, rect.h))


def format_word(value: int) -> str:
    return format(value, DISPLAY_CONFIG.address_format)


def draw_text(surface, font, text: str, position, color=TEXT, width=None) -> None:
    clip = surface.get_clip()
    x, y = position
    if y + font.get_height() > clip.bottom:
        draw_overflow(surface, font, clip)
        return
    available = clip.right - x
    width = available if width is None else min(width, available)
    if x >= clip.right:
        if clip.top <= y < clip.bottom:
            draw_overflow(surface, font, clip, y)
        return
    fitted = ellipsize(font, text, width)
    if text and not fitted:
        draw_overflow(surface, font, clip, y)
    else:
        surface.blit(font.render(fitted, True, color), position)
        record_text(surface, font, fitted, position)


def ellipsize(font, text, width):
    if font.size(text)[0] <= width:
        return text
    if font.size("...")[0] > width:
        return ""
    while text and font.size(text + "...")[0] > width:
        text = text[:-1]
    return text + "..."


def draw_overflow(surface, font, rect, y=None):
    width, height = font.size("...")
    if rect.w < width or rect.h < height:
        return
    position = (rect.right - width - 2, rect.bottom - height if y is None else y)
    pygame.draw.rect(surface, PANEL, (*position, width + 2, height))
    surface.blit(font.render("...", True, DIM_TEXT), position)


def draw_panel(surface, rect, selected=False) -> None:
    pygame.draw.rect(surface, PANEL, rect)
    pygame.draw.rect(surface, HIGHLIGHT if selected else BORDER, rect, width=2)
