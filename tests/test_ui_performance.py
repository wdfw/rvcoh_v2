"""Regression guards against per-cycle/per-frame scans of total storage/history."""

from dataclasses import replace
from random import Random
from weakref import ref

import pygame
import pytest

from src.core.atomic import AtomicOperation
from src.core.elf import ELFImage, SourceRange
from src.io.console import Console, TerminalLine
from src.system import System
from src.ui import terminal_panel
from src.ui.app import App
from src.ui.cache_panel import CachePanel
from src.ui.terminal_panel import TerminalPanel
from tests.helpers import run_task
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import canvas  # noqa: F401
from tests.test_ui_cache_updated import cache_app


class IndexedOnly(list):
    """Rendering may index a visible range, but must never walk the whole storage."""

    def __iter__(self):
        raise AssertionError("full storage scan")


@pytest.mark.parametrize("capacity", [1024, 64 * 1024, 1024 * 1024])
def test_large_cache_idle_cycles_and_frames_do_not_snapshot_or_scan(
    capacity,
    canvas,  # noqa: F811
    monkeypatch,
):
    surface, fonts = canvas
    base = make_system([NOP] * 20 + EXIT, cores=4)
    config = replace(
        base.config,
        system=replace(base.config.system, use_cache=True),
        cache=replace(base.config.cache, capacity_bytes=capacity),
    )
    app = App(System(config, base.loader))
    calls = []
    original = CachePanel._snapshot

    def snapshot(line):
        calls.append(line)
        return original(line)

    monkeypatch.setattr(CachePanel, "_snapshot", staticmethod(snapshot))
    for cache in app.system.caches:
        cache.sets = IndexedOnly(cache.sets)
    for _ in range(5):
        app.step()
        app.draw(surface, fonts)
        assert not app.message
    assert calls == []
    # Late-page slicing, valid filtering and changed counts cannot enumerate all sets either.
    panel = app.cache_panels[0]
    panel.scroll(1000000, 5)
    panel.draw(surface, fonts, pygame.Rect(0, 0, 700, 300), None, False)
    assert len(panel.rows()) == capacity // config.cache.line_size_bytes
    panel.valid_only = True
    panel.draw(surface, fonts, pygame.Rect(0, 0, 700, 300), None, False)
    assert len(panel.rows()) == 0
    assert calls == []


@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_incremental_changes_match_full_scan_for_fill_snoop_atomic_eviction_and_flush(protocol):
    app = cache_app(protocol)
    caches, panels = app.system.caches, app.cache_panels
    base = app.system.config.dmem.base_address
    stride = caches[0].config.num_sets * caches[0].config.line_size_bytes
    operations = [
        caches[0].request_write(base, 7, 4),
        caches[1].request_read(base, 4),
        caches[1].request_write(base, 9, 4),
        caches[0].request_read(base, 4),
        caches[1].flush(),
        caches[0].request_atomic(base, AtomicOperation.ADD, 1),
        caches[0].request_load_reserved(base, 0),
        caches[0].request_store_conditional(base, 17, 0),
        caches[0].request_write(base + stride, 21, 4),
        caches[0].request_write(base + 2 * stride, 22, 4),
        caches[0].request_write(base, 23, 4),
        caches[0].flush(),
    ]
    cycle = 0
    for operation in operations:
        finished = False
        while not finished:
            before = []
            for panel in panels:
                panel.remember()
                before.append(
                    {
                        (i, w): panel._snapshot(line)
                        for i, ways in enumerate(panel.cache.sets)
                        for w, line in enumerate(ways)
                    }
                )
            try:
                next(operation)
            except StopIteration:
                finished = True
            cycle += 1
            for panel, previous in zip(panels, before, strict=True):
                panel.record_updates(cycle)
                changed = {
                    key
                    for key, old in previous.items()
                    if old != panel._snapshot(panel.cache.sets[key[0]][key[1]])
                }
                assert panel._changed == changed
                assert all(panel.updated_cycles[key] == cycle for key in changed)
                valid = {
                    i * panel.cache.config.associativity + w
                    for i, ways in enumerate(panel.cache.sets)
                    for w, line in enumerate(ways)
                    if line.valid
                }
                assert panel._valid == valid
                panel.valid_only = True
                assert {panel._flat((i, w)) for i, w, _ in panel.rows()} == (
                    valid | {panel._flat(key) for key in changed}
                )


def test_noop_and_change_then_restore_do_not_change_updated_cycle():
    panel = cache_app().cache_panels[0]
    line = panel.cache.sets[0][0]
    panel.remember()
    panel.cache.before_line_update(line)
    line.data[0] = 1
    panel.cache.before_line_update(line)
    line.data[0] = 0
    panel.record_updates(50)
    assert not panel.changed(0, 0, line)
    assert panel.updated_cycles[0, 0] is None


def test_observer_does_not_keep_discarded_panel_alive():
    cache = cache_app().system.caches[0]
    panel = CachePanel(cache, {})
    observed = ref(panel)
    del panel
    assert observed() is None
    run_task(cache.request_write(0x80000000, 7, 4))


@pytest.mark.parametrize("capacity", [1024, 1024 * 1024])
def test_one_written_line_copies_only_its_preimage_and_final_state(capacity, monkeypatch):
    base = make_system(EXIT)
    config = replace(
        base.config,
        system=replace(base.config.system, use_cache=True),
        cache=replace(base.config.cache, capacity_bytes=capacity),
    )
    app = App(System(config, base.loader))
    panel = app.cache_panels[0]
    calls = []
    original = panel._snapshot

    def snapshot(line):
        calls.append(line)
        return original(line)

    monkeypatch.setattr(panel, "_snapshot", snapshot)
    run_task(panel.cache.request_write(config.dmem.base_address, 7, 4))
    panel.record_updates(1)
    assert len(calls) == 2
    for _ in range(5):
        panel.remember()
        panel.record_updates(2)
        panel.rows()
    assert len(calls) == 2


def test_terminal_decodes_only_visible_rows_and_scroll_uses_length(canvas, monkeypatch):  # noqa: F811
    surface, fonts = canvas
    console = Console()
    console.display_lines = IndexedOnly([TerminalLine(i % 4, i, b"old") for i in range(100000)])
    panel = TerminalPanel(console)
    decoded = []
    original = panel.lines

    def lines(start=0, stop=None):
        assert stop is not None and stop - start <= panel.rows
        decoded.extend(range(start, min(stop, len(console.display_lines))))
        return original(start, stop)

    monkeypatch.setattr(panel, "lines", lines)
    texts = []
    monkeypatch.setattr(terminal_panel, "draw_text", lambda *a, **kw: texts.append(a[2]))
    rect = pygame.Rect(0, 0, 700, 300)
    panel.draw(surface, fonts, rect)
    assert len(decoded) == panel.rows
    assert decoded[-1] == 99999
    console.display_lines[-1].data = b"new partial output"
    panel.draw(surface, fonts, rect)
    assert any("new partial output" in text for text in texts)
    count = len(decoded)
    panel.scroll(1)
    _ = panel.offset
    panel.offset = 5
    panel.handle_key(pygame.K_HOME)
    panel.handle_key(pygame.K_END)
    assert len(decoded) == count


def test_source_index_preserves_first_match_overlaps_unsorted_ranges_and_gaps():
    random = Random(123)
    ranges = tuple(
        SourceRange(start, start + random.randrange(0, 20), "main.c", i)
        for i in range(200)
        for start in [random.randrange(0, 200)]
    )
    image = ELFImage(0, (), {}, ranges)
    for address in range(-1, 225):
        expected = next((s for s in ranges if s.start_address <= address < s.end_address), None)
        assert image.source_at(address) is expected
    index = image._source_index
    assert image.source_at(100) is image.source_at(100)
    assert image._source_index is index


def test_source_index_reuses_precomputed_search_arrays():
    ranges = tuple(SourceRange(i * 8, i * 8 + 4, "main.c", i) for i in range(100000))
    image = ELFImage(0, (), {}, ranges)
    assert image.source_at(799992) is ranges[-1]
    starts, ends, ordered = image._source_index
    # Replacing only the cached sequence with an iteration guard keeps indexed access valid.
    image.__dict__["_source_index"] = starts, ends, IndexedOnly(ordered)
    assert image.source_at(799992) is ranges[-1]
    assert image.source_at(799996) is None
