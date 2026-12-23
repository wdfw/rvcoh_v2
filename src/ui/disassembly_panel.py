"""Read-only RV32 instruction view following the Hart PC in executable ELF segments."""

import pygame

from src.config import DISPLAY_CONFIG
from src.config.hart import INSTRUCTION_SIZE
from src.cpu.decoder import decode
from src.ui.hart_panel import instruction_text
from src.ui.scroll_position import ScrollPosition
from src.ui.theme import DIM_TEXT, LINE_HEIGHT, PC_TEXT, draw_pc_background, draw_text


def assembly_at(imem, address):
    try:
        word = imem.peek(address, INSTRUCTION_SIZE)
    except (ValueError, IndexError):
        return "(unreadable)"
    try:
        return instruction_text(decode(word))
    except ValueError:
        return f".word 0x{word:08x} (unsupported)"


class DisassemblyPanel:
    def __init__(self, image, hart):
        self.image, self.hart = image, hart
        self.reset()

    def reset(self):
        self.position = ScrollPosition()
        self.follow_pc = True
        self.segment = None
        self.rows = 1

    def sync(self):
        segment = next(
            (
                s
                for s in self.image.segments
                if s.flags & 1 and s.address <= self.hart.pc < s.end_address
            ),
            None,
        )
        if segment != self.segment:
            self.segment = segment
            self.follow_pc = True
            self.position.top = 0
        count = segment.memory_size // INSTRUCTION_SIZE if segment else 0
        self.position.resize(self.rows, count)
        if segment and self.follow_pc:
            current = (self.hart.pc - segment.address) // INSTRUCTION_SIZE
            self.position.top = max(0, min(current - self.rows // 2, count - self.rows))
        return count

    def scroll(self, delta, *, by_page=False):
        count = self.sync()
        self.position.move(delta, count, by_page=by_page)
        self.follow_pc = False

    def line(self, address):
        return assembly_at(self.hart.imem, address)

    def draw(self, surface, fonts, rect, rows):
        self.rows = rows
        count = self.sync()
        pc = DISPLAY_CONFIG.format_address(self.hart.pc)
        heading = f"PC {pc}" if self.segment else f"PC {pc} (outside executable ELF segment)"
        draw_text(surface, fonts.small, heading, rect.topleft, DIM_TEXT, rect.width)
        if not self.segment:
            return
        y = rect.top + LINE_HEIGHT
        for index in range(self.position.top, min(self.position.top + rows, count)):
            address = self.segment.address + index * INSTRUCTION_SIZE
            selected = address == self.hart.pc
            if selected:
                draw_pc_background(
                    surface, pygame.Rect(rect.left, y, rect.width, LINE_HEIGHT), [self.hart.hart_id]
                )
            text = f"{'>' if selected else ' '} {address:08x}  {self.line(address)}"
            draw_text(
                surface,
                fonts.small,
                text,
                (rect.left, y),
                PC_TEXT if selected else DIM_TEXT,
                rect.width,
            )
            y += LINE_HEIGHT
