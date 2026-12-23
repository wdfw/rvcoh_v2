"""Proportional RV32 address bits with colored fields and bracket labels."""

from dataclasses import dataclass

import pygame

from src.ui.launcher_widgets import MUTED

TAG = "#3266a5"
SET = "#8260ae"
OFFSET = "#008697"


@dataclass(frozen=True)
class AddressField:
    name: str
    low: int
    bits: int

    @property
    def bit_range(self):
        if not self.bits:
            return "no bits"
        high = self.low + self.bits - 1
        return f"[{high}:{self.low}]" if high != self.low else f"[{self.low}]"


def address_fields(cache):
    """Only address bits exist here; ways do not consume address bits."""
    offset = min(32, cache.line_size_bytes.bit_length() - 1)
    sets = min(32 - offset, cache.num_sets.bit_length() - 1)
    return (
        AddressField("Tag", offset + sets, 32 - offset - sets),
        AddressField("Set", offset, sets),
        AddressField("Offset", 0, offset),
    )


class CacheLayoutDiagram:
    height = 320

    def __init__(self, config, ui):
        self.ui = ui
        self.fields = address_fields(config.cache)
        self.boxes = []
        self.labels = []

    def centered_text(self, text, center, y, color):
        font = self.ui.small
        self.ui.text(text, (center - font.size(text)[0] // 2, y), color, font)

    def draw(self, width, top):
        ui = self.ui
        self.boxes, self.labels = [], []
        ui.text("Cache address / 32 bits", (24, top), font=ui.heading)
        cell = (width - 64) // 32
        left = (width - 32 * cell) // 2
        y = top + 68
        colors = (TAG, SET, OFFSET)
        fills = ("#d9e7f7", "#e8ddf3", "#d3eeeb")
        purposes = ("Block identity", "Set index", "Byte in line")
        occupied = []
        missing = []
        for field, color, fill, purpose in zip(self.fields, colors, fills, purposes, strict=True):
            if not field.bits:
                missing.append(f"{field.name}: 0 bits")
                continue
            x = left + (32 - field.low - field.bits) * cell
            end = x + field.bits * cell
            for index in range(field.bits):
                rect = pygame.Rect(x + index * cell, y, cell, 46)
                self.boxes.append(rect.copy())
                pygame.draw.rect(ui.surface, fill, rect)
                pygame.draw.rect(ui.surface, color, rect, 1)
                bit = field.low + field.bits - 1 - index
                self.centered_text(str(bit), rect.centerx, y - 23, MUTED)

            # |____| bracket spans exactly the bits assigned to this field.
            bracket_y = y + 58
            pygame.draw.lines(
                ui.surface,
                color,
                False,
                [
                    (x, bracket_y),
                    (x, bracket_y + 9),
                    (end - 1, bracket_y + 9),
                    (end - 1, bracket_y),
                ],
                2,
            )
            lines = (field.name, f"{field.bits} bits", purpose)
            label_w = max(ui.small.size(text)[0] for text in lines) + 8
            center = max(label_w // 2 + 12, min((x + end) // 2, width - label_w // 2 - 12))
            label = pygame.Rect(center - label_w // 2, bracket_y + 18, label_w, 60)
            while any(label.colliderect(other) for other in occupied):
                label.y += 64
            occupied.append(label)
            self.labels.append(label.copy())
            if label.y > bracket_y + 18:
                pygame.draw.line(
                    ui.surface,
                    color,
                    ((x + end) // 2, bracket_y + 9),
                    ((x + end) // 2, label.y - 4),
                    1,
                )
            for index, text in enumerate(lines):
                self.centered_text(text, center, label.y + index * 20, color)
        if missing:
            ui.text("  |  ".join(missing), (24, top + 280), MUTED, ui.small)
