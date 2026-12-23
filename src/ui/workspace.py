"""Mouse docking, tab selection and resizable CPU/cache cells."""

import pygame

from src.ui.dock_layout import TAB_HEIGHT, DockLayout, hart_cells, page_label
from src.ui.theme import BORDER, HIGHLIGHT, PANEL, TEXT, draw_panel, draw_text, hart_color

DRAG_DISTANCE = 6


class Workspace:
    def __init__(self, count):
        self.layout = DockLayout(count)
        self.focused_cell = None
        self.cell_ratios = dict.fromkeys(range(count), 0.58)
        self.code_ratios = dict.fromkeys(range(count), 0.5)
        self.pressed_tab = None
        self.dragging = False
        self.resizing = None
        self.pointer = (0, 0)
        self.last_click = (None, -1000)

    def cells(self, group):
        hart, _, divider = hart_cells(group.content, self.cell_ratios[group.active])
        return hart, self.code_cells(group)[0], divider

    def code_cells(self, group):
        """Split the lower row into cache and source-code cells."""
        _, lower, _ = hart_cells(group.content, self.cell_ratios[group.active])
        gap = min(6, lower.w)
        width = int(max(0, lower.w - gap) * self.code_ratios[group.active])
        cache = pygame.Rect(lower.x, lower.y, width, lower.h)
        divider = pygame.Rect(cache.right, lower.y, gap, lower.h)
        code = pygame.Rect(divider.right, lower.y, lower.right - divider.right, lower.h)
        return cache, code, divider

    def tabs(self, group):
        width = min(160, max(80, group.rect.w // max(1, len(group.pages))))
        capacity = max(1, group.rect.w // width)
        group.tab_offset = min(group.tab_offset, max(0, len(group.pages) - capacity))
        return [
            (
                page,
                pygame.Rect(
                    group.rect.x + i * width, group.rect.y, min(width, group.rect.w), TAB_HEIGHT
                ),
            )
            for i, page in enumerate(group.pages[group.tab_offset : group.tab_offset + capacity])
        ]

    def select(self, page):
        self.focused_cell = None
        group = self.layout.activate(page)
        if page not in [item for item, _ in self.tabs(group)]:
            group.tab_offset = group.pages.index(page)

    def mouse_down(self, position):
        self.pointer = position
        for group in self.layout.visible_groups():
            if not group.rect.collidepoint(position):
                continue
            self.layout.focused = group
            self.focused_cell = None
            for page, rect in self.tabs(group):
                if rect.collidepoint(position):
                    self._press_tab(page, group, position)
                    return page
            self._select_cell(group, position)
            return group.active
        if not self.layout.maximized:
            for split in self.layout.splits():
                if split.divider.collidepoint(position):
                    self.resizing = split
                    break
        return None

    def mouse_move(self, position):
        self.pointer = position
        if self.resizing is not None:
            if isinstance(self.resizing, tuple):
                group, _ = self.resizing
                ratio = (position[0] - group.content.x) / max(1, group.content.w - 6)
                self.code_ratios[group.active] = min(0.95, max(0.05, ratio))
            elif self.resizing in self.layout.groups():
                group = self.resizing
                ratio = (position[1] - group.content.y) / max(1, group.content.h - 6)
                self.cell_ratios[group.active] = min(0.95, max(0.05, ratio))
            else:
                self.layout.resize(self.resizing, position)
        if self.pressed_tab:
            _, start = self.pressed_tab
            self.dragging = (
                self.dragging or pygame.Vector2(start).distance_to(position) > DRAG_DISTANCE
            )

    def mouse_up(self, position):
        if self.dragging:
            self.last_click = (None, -1000)
            target = self.drop_target(position)
            if target:
                group, edge, _ = target
                index = None
                for page, rect in self.tabs(group):
                    if rect.collidepoint(position):
                        index = group.pages.index(page)
                self.layout.move_page(self.pressed_tab[0], group, edge, index)
                self.focused_cell = None
        self.cancel_drag()

    def cancel_drag(self):
        self.pressed_tab = self.resizing = None
        self.dragging = False

    def scroll_tabs(self, position, delta):
        for group in self.layout.visible_groups():
            bar = pygame.Rect(group.rect.x, group.rect.y, group.rect.w, TAB_HEIGHT)
            if bar.collidepoint(position):
                group.tab_offset = min(max(0, group.tab_offset - delta), len(group.pages) - 1)

    def drop_target(self, position):
        for group in self.layout.visible_groups():
            if not group.rect.collidepoint(position):
                continue
            rect = group.content
            edge = "center"
            if position[1] >= rect.top:
                x = (position[0] - rect.x) / max(1, rect.w)
                y = (position[1] - rect.y) / max(1, rect.h)
                distance, candidate = min(
                    (x, "left"), (1 - x, "right"), (y, "top"), (1 - y, "bottom")
                )
                if distance < 0.22:
                    edge = candidate
            preview = rect.copy()
            if edge in ("left", "right"):
                preview.w //= 2
                if edge == "right":
                    preview.right = rect.right
            if edge in ("top", "bottom"):
                preview.h //= 2
                if edge == "bottom":
                    preview.bottom = rect.bottom
            return group, edge, preview
        return None

    def draw_tabs(self, surface, fonts):
        for group in self.layout.visible_groups():
            bar = pygame.Rect(group.rect.x, group.rect.y, group.rect.w, TAB_HEIGHT)
            draw_panel(surface, bar)
            clip = surface.get_clip()
            surface.set_clip(bar.clip(clip))
            tabs = self.tabs(group)
            for page, rect in tabs:
                active = page == group.active
                pygame.draw.rect(surface, BORDER if active else PANEL, rect.inflate(-4, -4))
                draw_text(
                    surface,
                    fonts.small,
                    page_label(page),
                    rect.move(8, 7).topleft,
                    hart_color(page) if isinstance(page, int) else HIGHLIGHT if active else TEXT,
                    rect.w - 16,
                )
            if len(tabs) < len(group.pages):
                draw_text(surface, fonts.small, "...", (bar.right - 26, bar.y + 7), HIGHLIGHT, 24)
            surface.set_clip(clip)

    def draw_overlay(self, surface, fonts):
        for group in self.layout.visible_groups():
            if group is self.layout.focused:
                pygame.draw.rect(surface, HIGHLIGHT, self.focus_rect(), 2)
        if not self.dragging:
            return
        target = self.drop_target(self.pointer)
        if target:
            rect = target[2]
            overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
            overlay.fill((*HIGHLIGHT, 40))
            surface.blit(overlay, rect)
            pygame.draw.rect(surface, HIGHLIGHT, rect, 2)
        draw_text(
            surface,
            fonts.small,
            page_label(self.pressed_tab[0]),
            (self.pointer[0] + 12, self.pointer[1] + 12),
            HIGHLIGHT,
        )

    def focus_rect(self):
        group = self.layout.focused
        if self.focused_cell is None:
            return group.rect
        if isinstance(group.active, int):
            if self.focused_cell == "code":
                return self.code_cells(group)[1]
            hart, cache, _ = self.cells(group)
            return hart if self.focused_cell == "hart" else cache
        return group.content

    def _select_cell(self, group, position):
        if not group.content.collidepoint(position):
            return
        if isinstance(group.active, int):
            hart, cache, divider = self.cells(group)
            _, code, code_divider = self.code_cells(group)
            if divider.collidepoint(position):
                self.resizing = group
            elif code_divider.collidepoint(position):
                self.resizing = (group, "code")
            elif hart.collidepoint(position):
                self.focused_cell = "hart"
            elif cache.collidepoint(position):
                self.focused_cell = "cache"
            elif code.collidepoint(position):
                self.focused_cell = "code"
        else:
            self.focused_cell = "content"

    def _press_tab(self, page, group, position):
        group.active = page
        now = pygame.time.get_ticks()
        if self.last_click[0] == page and now - self.last_click[1] < 350:
            self.layout.maximized = None if self.layout.maximized else group
            self.last_click = (None, -1000)
        else:
            self.last_click = (page, now)
            self.pressed_tab = (page, position)
