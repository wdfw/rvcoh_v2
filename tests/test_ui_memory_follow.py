"""DMEM follows selected-Hart accesses without changing simulated storage."""

from types import SimpleNamespace

import pygame
import pytest

from src.core.event import Event, EventComponent, EventOperation
from src.ui import imem_panel, memory_panel
from src.ui.app import App
from src.ui.memory_panel import MemoryPanel
from tests.test_system import EXIT, LOAD, STORE, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401


@pytest.mark.parametrize("instruction", [LOAD, STORE])
@pytest.mark.parametrize("memory", [0, 3])
def test_hidden_dmem_remembers_each_hart_and_follows_after_completion(canvas, instruction, memory):  # noqa: F811
    app = App(make_system([instruction, *EXIT], cores=4, bus=0, memory=memory))
    panel = app.memory_panel
    targets = [panel.base + 0x100 + index * 0x100 for index in range(4)]
    for hart, address in zip(app.system.harts, targets, strict=True):
        hart.write_reg(1, address)
    while not app.system.finished:
        app.step()  # No drawing and no DMEM tab needed to retain each access.
    before = snapshot(app.system)
    app.workspace.select("DMEM")
    for index, address in enumerate(targets):
        app.selected = index
        for size in [(400, 300), (800, 600)]:
            panel.draw(*canvas, pygame.Rect(0, 0, *size), index)
            assert panel.last_accesses[index][1] == address
            assert address in [row[0] for row in panel.rows()]
    assert snapshot(app.system) == before
    app.reset()
    assert panel.follow_access and not panel.last_accesses and not panel._observed_tasks


def test_manual_navigation_disables_follow_and_home_restores_selected_hart(canvas):  # noqa: F811
    app = App(make_system([LOAD, *EXIT], cores=2, bus=0))
    panel = app.memory_panel
    for hart in app.system.harts:
        hart.write_reg(1, panel.base + 0x300 + hart.hart_id * 0x100)
    app.step()
    app.selected = 1
    app.workspace.select("DMEM")
    app.draw(*canvas)
    for action in (
        lambda: app.handle_key(pygame.K_DOWN),
        lambda: app.handle_key(pygame.K_RIGHT),
        lambda: panel.go_to("Address", panel.base + 4),
        lambda: app.scroll(app.workspace.layout.focused.content.center, -1),
    ):
        action()
        assert not panel.follow_access
        first = panel.rows()[0][0]
        app.draw(*canvas)
        assert panel.rows()[0][0] == first
        app.handle_key(pygame.K_HOME)
        assert panel.follow_access
        assert panel.base + 0x400 in [row[0] for row in panel.rows()]
    with pytest.raises(ValueError):
        panel.go_to("Address", panel.base - 1)
    assert panel.follow_access


def test_recording_uses_new_events_and_peer_writeback_owner():
    system = make_system(EXIT, cores=2)
    panel = MemoryPanel(system)
    writeback = Event(
        1,
        component=EventComponent.MEMORY,
        operation=EventOperation.WRITE,
        address=panel.base + 128,
        size=16,
        writer_hart_id=0,
    )
    writeback.start(2)
    task = SimpleNamespace(hart_id=1, events=[writeback])
    system.active_transactions = [task]
    panel.record_accesses()
    assert panel.last_accesses == {0: (2, panel.base + 128)}

    class OnlyNew(list):
        def __getitem__(self, key):
            assert isinstance(key, slice) and key.start == 1
            return super().__getitem__(key)

    fetch = Event(0, component=EventComponent.MEMORY, operation=EventOperation.READ, address=0)
    task.events = OnlyNew([writeback, fetch])
    panel.record_accesses()
    assert panel.last_accesses == {0: (2, panel.base + 128)}
    system.active_transactions.clear()
    panel.record_accesses()
    assert not panel._observed_tasks and 0 in panel.last_accesses


@pytest.mark.parametrize("kind", ["imem", "dmem"])
@pytest.mark.parametrize("following", [True, False])
def test_follow_status_names_hart_instead_of_on(canvas, monkeypatch, kind, following):  # noqa: F811
    app = App(make_system(EXIT, cores=4))
    module = imem_panel if kind == "imem" else memory_panel
    panel = app.imem_panel if kind == "imem" else app.memory_panel
    if kind == "imem":
        panel.follow_pc = following
    else:
        panel.follow_access = following
    texts = []
    monkeypatch.setattr(module, "draw_text", lambda *args, **kwargs: texts.append(args[2]))
    panel.draw(*canvas, pygame.Rect(0, 0, 600, 400), 3)
    status = next(text for text in texts if text.startswith("Page "))
    assert status.endswith("follow: H3" if following else "follow: off")
    assert "follow:on" not in status and "H3 follow" not in status
