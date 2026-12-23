"""Cache diagram geometry and address fields follow the current configuration."""

from dataclasses import replace
from types import SimpleNamespace

import pygame
import pytest

from src.cache.cache import Cache
from src.config import Config
from src.config.cache import CacheConfig
from src.ui.cache_layout_view import address_fields
from src.ui.system_layout_view import SystemLayoutView


@pytest.mark.parametrize("sets,ways,line", [(1, 1, 4), (32, 2, 16), (128, 4, 64), (8, 8, 32)])
def test_bit_fields_match_cache_address_decoder(sets, ways, line):
    cache = CacheConfig(capacity_bytes=sets * ways * line, associativity=ways, line_size_bytes=line)
    fields = address_fields(cache)
    assert sum(field.bits for field in fields) == 32
    for address in (0, 1, 3, 4, 0x80000024, 0xFFFFFFFF):
        decoded = tuple((address >> f.low) & ((1 << f.bits) - 1) for f in fields)
        assert decoded == Cache.decode_address(SimpleNamespace(config=cache), address)
    # Associativity changes capacity, not the address split, when the set count is fixed.
    assert (
        address_fields(
            replace(cache, capacity_bytes=cache.capacity_bytes * 2, associativity=ways * 2)
        )
        == fields
    )


def test_default_and_zero_bit_ranges():
    assert [(f.bits, f.bit_range) for f in address_fields(CacheConfig())] == [
        (23, "[31:9]"),
        (5, "[8:4]"),
        (4, "[3:0]"),
    ]
    fields = address_fields(CacheConfig(capacity_bytes=4, line_size_bytes=4, associativity=1))
    assert fields[1].bits == 0
    assert fields[1].bit_range == "no bits"
    assert fields[2].bits == 2


@pytest.mark.parametrize(
    "sets,ways,line",
    [
        (1, 1, 4),
        (2, 1, 4),
        (32, 2, 16),
        (128, 4, 64),
        (8, 8, 32),
        (1 << 29, 1, 4),
    ],
)
@pytest.mark.parametrize("enabled", [True, False])
def test_diagram_renders_without_overlapping_or_clipping_boxes(
    sets, ways, line, enabled, monkeypatch
):
    config = Config()
    config = replace(
        config,
        system=replace(config.system, use_cache=enabled),
        cache=CacheConfig(
            capacity_bytes=sets * ways * line, associativity=ways, line_size_bytes=line
        ),
    )
    view = SystemLayoutView(config)
    texts = []
    original = view.ui.text

    def record(text, *args, **kwargs):
        texts.append(text)
        original(text, *args, **kwargs)

    monkeypatch.setattr(view.ui, "text", record)
    surface = view.render(1100)
    boxes = view.cache_diagram.boxes
    assert len(boxes) == 32
    assert len({rect.size for rect in boxes}) == 1
    assert all(surface.get_rect().contains(rect) for rect in boxes)
    assert all(not a.colliderect(b) for i, a in enumerate(boxes) for b in boxes[i + 1 :])
    labels = view.cache_diagram.labels
    assert all(surface.get_rect().contains(rect) for rect in labels)
    assert all(not a.colliderect(b) for i, a in enumerate(labels) for b in labels[i + 1 :])
    for field in address_fields(config.cache):
        if field.bits:
            assert field.name in texts
            assert f"{field.bits} bits" in texts
        else:
            assert any(f"{field.name}: 0 bits" in text for text in texts)
    assert "Set-associative array" not in texts
    assert "One cache line / stored fields" not in texts
    # Minimum launcher-supported window still reaches the last diagram section.
    view.draw(pygame.Surface((820, 600)))
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_END), 600)
    assert view.scroll == view.max_scroll > 0
