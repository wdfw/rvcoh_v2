"""Pygame launcher geometry, editing, dialogs and display lifecycle."""

import sys
from pathlib import Path

import pygame
import pytest

from src.config import Config
from src.ui import launcher
from src.ui.launcher import Launcher
from src.ui.launcher_dialog import FileDialog
from src.ui.launcher_view import LauncherView
from src.ui.launcher_widgets import Entry, FormUI, Value
from src.ui.toolchain import CompileResult


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    Launcher.open_display()
    instance = Launcher(root=tmp_path)
    instance.view = LauncherView(instance)
    yield instance
    pygame.quit()


def click(view, pos):
    view.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=pos))


@pytest.mark.parametrize("size", [(1120, 860), (820, 620)])
def test_fields_actions_and_scrolling_fit(app, size):
    surface = pygame.Surface(size)
    view = app.view
    view.draw(surface)
    for key in ("program", "config", "output"):
        entry = view.ui.entries[app.variables[key]]
        assert entry.rect.w >= 250
        assert surface.get_rect().contains(entry.rect)
    for rect, _ in view.ui.hits:
        assert surface.get_rect().contains(rect)
    for section in app.form.defaults:
        view.switch(tab="Config", section=section)
        view.scroll = 100000
        view.draw(surface)
        assert 0 <= view.scroll <= view.max_scroll
        entries = [
            entry for entry in view.ui.visible if entry.variable in app.form.variables.values()
        ]
        assert entries
        assert view.content.contains(entries[-1].rect)
        assert all(entry.rect.left >= 0 and entry.rect.right < size[0] for entry in entries)


def test_scrolling_is_routed_to_hovered_panel(app, monkeypatch):
    view = app.view
    view.draw(pygame.display.get_surface())
    app.write_log("line\n" * 80)
    view.draw(pygame.display.get_surface())
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.log_rect.center)
    view.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
    assert view.log_scroll == 3 and view.scroll == 0
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.content.center)
    view.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
    assert view.scroll == 44 and view.log_scroll == 3


def test_text_input_selection_clipboard_and_tab(app, monkeypatch):
    view = app.view
    view.draw(pygame.display.get_surface())
    variable = app.variables["program"]
    click(view, view.ui.entries[variable].rect.center)
    view.handle(pygame.event.Event(pygame.TEXTINPUT, text="測試 path/main.c"))
    assert variable.get() == "測試 path/main.c"
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_a, mod=pygame.KMOD_CTRL))
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: "new path.c\n")
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_v, mod=pygame.KMOD_CTRL))
    assert variable.get() == "new path.c"
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
    assert view.ui.focus.variable is app.variables["config"]


def test_delete_and_shift_selection():
    variable = Value("abcd")
    entry = Entry(variable)
    entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=pygame.KMOD_SHIFT))
    entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_BACKSPACE, mod=0))
    assert variable.get() == "abc"
    entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_HOME, mod=0))
    entry.key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_DELETE, mod=0))
    assert variable.get() == "bc"


def test_dropdown_and_busy_guard(app):
    view = app.view
    surface = pygame.display.get_surface()
    view.switch(tab="Config")
    view.draw(surface)
    variable = app.form.variables["system", "num_cores"]
    rect = view.ui.entries[variable].rect
    click(view, (rect.right - 10, rect.centery))
    view.draw(surface)
    click(view, (rect.centerx, rect.bottom + 32 + 16))
    assert variable.get() == "2" and view.ui.dropdown is None
    app.busy = True
    view.handle(pygame.event.Event(pygame.TEXTINPUT, text="9"))
    assert variable.get() == "2"


def test_error_modal_blocks_underlying_form(app):
    view = app.view
    app._compile_error("main.c:1: error: invalid C")
    view.draw(pygame.display.get_surface())
    variable = app.variables["program"]
    click(view, view.ui.entries[variable].rect.center)
    view.handle(pygame.event.Event(pygame.TEXTINPUT, text="wrong"))
    assert variable.get() == ""
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
    assert app.message is None


def test_file_picker_navigation_filter_and_spaces(app, tmp_path):
    folder = tmp_path / "中文 folder"
    folder.mkdir()
    source = folder / "hello world.c"
    source.write_text("int main(void) { return 0; }", encoding="utf-8")
    (folder / "ignored.txt").write_text("ignored")
    selected = []
    dialog = FileDialog(str(tmp_path), selected.append, suffixes=(".c", ".elf"))
    dialog.path.set(folder)
    dialog.refresh()
    assert dialog.items == [source]
    dialog.name.set(source.name)
    dialog.draw(pygame.display.get_surface())
    dialog.accept()
    assert dialog.done and selected == [str(source)]


def test_save_picker_requires_overwrite_confirmation(app, tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("existing")
    selected = []
    dialog = FileDialog(str(path), selected.append, save=True)
    dialog.accept()
    assert not dialog.done and not selected
    dialog.accept()
    assert dialog.done and selected == [str(path)]


def test_picker_cancel_and_new_output_folder(app, tmp_path):
    selected = []
    dialog = FileDialog(str(tmp_path), selected.append, directory=True)
    dialog.name.set("new output")
    dialog.accept()
    assert selected == [str(tmp_path / "new output")]
    dialog = FileDialog(str(tmp_path), selected.append)
    dialog.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    assert dialog.done and len(selected) == 1


def test_run_returns_with_live_fonts_after_pygame_quit(app, monkeypatch):
    elf = Path(__file__).resolve().parents[1] / "example/hello_world/build/main.elf"

    def simulator(model, title):
        pygame.quit()

    monkeypatch.setattr(launcher, "run_window", simulator)
    app._run(CompileResult(True, elf, elf.parent.parent, ""), Config())
    assert pygame.display.get_init()
    assert pygame.display.get_caption()[0] == "RVCOH v2 - Launcher"
    app.view.draw(pygame.display.get_surface())
    assert isinstance(app.view.ui, FormUI)


def test_import_does_not_load_tkinter():
    assert "tkinter" not in sys.modules


def test_tab_reveals_offscreen_fields(app):
    view = app.view
    surface = pygame.Surface((820, 620))
    view.switch(tab="Config", section="instruction")
    view.draw(surface)
    for _ in range(63):
        view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
        view.draw(surface)
        entry = view.ui.focus
        if entry.variable in app.form.variables.values():
            assert view.content.contains(entry.rect)


def test_log_divider_can_be_dragged(app):
    view = app.view
    surface = pygame.display.get_surface()
    view.draw(surface)
    original = view.log_rect.height
    point = (surface.get_width() // 2, view.content.bottom + 6)
    click(view, point)
    view.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(point[0], point[1] - 80)))
    view.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=point))
    view.draw(surface)
    assert view.log_rect.height == original + 80


def test_connected_page_tabs_switch_and_stay_fixed_when_scrolling(app):
    view = app.view
    surface = pygame.display.get_surface()
    view.draw(surface)
    assert view.page_tabs["Compiler"].bottom == view.page_rect.top
    assert view.page_tabs["Compiler"].right == view.page_tabs["Config"].left
    click(view, view.page_tabs["Config"].center)
    view.draw(surface)
    click(view, view.section_tabs["instruction"].center)
    view.draw(surface)
    assert view.tab == "Config" and view.section == "instruction"
    assert view.section_tabs["system"].top == view.page_tabs["Config"].bottom
    assert view.section_tabs["system"].left == view.page_tabs["Compiler"].left
    assert view.section_tabs["instruction"].bottom == view.content.top
    tabs = {key: rect.copy() for key, rect in view.section_tabs.items()}
    view.scroll = 200
    view.draw(surface)
    assert view.section_tabs == tabs


@pytest.mark.parametrize("size", [(820, 620), (1120, 860), (1440, 900)])
def test_instruction_labels_do_not_overlap_inputs(app, size):
    view = app.view
    view.switch(tab="Config", section="instruction")
    view.draw(pygame.Surface(size))
    fields = [
        (key, value)
        for (section, key), value in app.form.variables.items()
        if section == "instruction"
    ]
    column_width = (size[0] - 100) // 3
    for index, (key, variable) in enumerate(fields):
        label_left = 40 + (index % 3) * column_width
        entry = view.ui.entries[variable]
        assert label_left + view.ui.font.size(key)[0] + 16 <= entry.rect.left
        assert entry.rect.width >= 60
