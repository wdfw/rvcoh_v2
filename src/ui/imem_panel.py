"""Shared, read-only executable blocks with all Hart PCs on one assembly view."""

import pygame

from src.config.hart import INSTRUCTION_SIZE
from src.ui.disassembly_panel import assembly_at
from src.ui.goto_control import GOTO_HEIGHT, GoToControl
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import (
    DIM_TEXT,
    LINE_HEIGHT,
    PADDING,
    PC_TEXT,
    TEXT,
    draw_panel,
    draw_pc_background,
    draw_text,
    hart_color,
)


class ImemPanel:
    def __init__(self, system):
        self.system = system
        self.blocks = []
        self.count = 0
        for segment in sorted(system.image.segments, key=lambda s: s.address):
            if segment.flags & 1:
                end = self.count + 1 + segment.memory_size // INSTRUCTION_SIZE
                self.blocks.append((self.count, end, segment))
                self.count = end
        self.symbols = {}
        for name, address in system.image.symbols.items():
            self.symbols.setdefault(address, []).append(name)
        self.goto = GoToControl(self.go_to)
        self.reset()

    def go_to(self, mode, address):
        row = self.pc_row(address - address % INSTRUCTION_SIZE)
        if row is None:
            raise ValueError("Address not in executable IMEM")
        self.position.top = row
        self.follow_pc = False

    def reset(self):
        self.position = ScrollPosition()
        self.rows = 1
        self.follow_pc = True
        self.goto.reset()

    def resize(self, rect):
        self.rows = max(0, (rect.h - 2 * PADDING - 80 - GOTO_HEIGHT) // LINE_HEIGHT)
        self.position.resize(self.rows, self.count)

    def pc_row(self, pc):
        for start, end, segment in self.blocks:
            if (
                segment.address <= pc < segment.end_address
                and (pc - segment.address) % INSTRUCTION_SIZE == 0
            ):
                row = start + 1 + (pc - segment.address) // INSTRUCTION_SIZE
                if row < end:
                    return row
        return None

    def sync(self, hart_id):
        row = self.pc_row(self.system.harts[hart_id].pc)
        if self.follow_pc and row is not None:
            self.position.top = (row // self.position.page_size) * self.position.page_size

    def home(self, hart_id):
        self.follow_pc = True
        self.sync(hart_id)

    def scroll(self, delta, *, by_page=False):
        self.position.move(delta, self.count, by_page=by_page)
        self.follow_pc = False

    def row(self, index):
        for start, end, segment in self.blocks:
            if start <= index < end:
                if index == start:
                    return None, f"Block {segment.address:08x} - {segment.end_address - 1:08x}"
                address = segment.address + (index - start - 1) * INSTRUCTION_SIZE
                label = ", ".join(self.symbols.get(address, []))
                suffix = f"  <{label}>" if label else ""
                return address, f"{address:08x}  {assembly_at(self.system.imem, address)}{suffix}"
        return None, ""

    def draw(self, surface, fonts, rect, selected=0):
        self.resize(rect)
        self.sync(selected)
        draw_panel(surface, rect)
        clip = surface.get_clip()
        surface.set_clip(rect.inflate(-4, -4).clip(clip))
        try:
            x, y, width = rect.x + PADDING, rect.y + PADDING, max(0, rect.w - 2 * PADDING)
            draw_text(surface, fonts.title, "IMEM / Assembly", (x, y), width=width)
            y += 26
            for i, hart in enumerate(self.system.harts):
                cell_width = width // len(self.system.harts)
                draw_text(
                    surface,
                    fonts.small,
                    f"H{hart.hart_id}",
                    (x + i * cell_width, y),
                    hart_color(hart.hart_id),
                    cell_width,
                )
            y += LINE_HEIGHT
            pages = max(1, (self.count + self.position.page_size - 1) // self.position.page_size)
            status = (
                f"Page {self.position.page + 1}/{pages}  "
                f"follow: {'H' + str(selected) if self.follow_pc else 'off'}"
            )
            draw_text(surface, fonts.small, status, (x, y), DIM_TEXT, width)
            y += LINE_HEIGHT
            if not self.blocks:
                draw_text(surface, fonts.small, "No executable ELF blocks", (x, y), DIM_TEXT, width)
            for index in range(self.position.top, min(self.position.top + self.rows, self.count)):
                address, text = self.row(index)
                ids = [
                    h.hart_id for h in self.system.harts if address is not None and h.pc == address
                ]
                if ids:
                    draw_pc_background(surface, pygame.Rect(x, y, width, LINE_HEIGHT), ids)
                draw_text(
                    surface,
                    fonts.small,
                    text,
                    (x, y),
                    PC_TEXT if ids else DIM_TEXT if address is None else TEXT,
                    width,
                )
                y += LINE_HEIGHT
            draw_text(
                surface,
                fonts.small,
                "" if self.goto.error else "[↑↓]scroll [←→]page [Home]PC",
                (x, rect.bottom - PADDING - GOTO_HEIGHT - LINE_HEIGHT),
                DIM_TEXT,
                width,
            )
            self.goto.draw(
                surface,
                fonts,
                pygame.Rect(
                    rect.x + PADDING,
                    rect.bottom - PADDING - GOTO_HEIGHT,
                    max(0, rect.w - 2 * PADDING),
                    GOTO_HEIGHT,
                ),
            )
        finally:
            surface.set_clip(clip)
