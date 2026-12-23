"""Pygame launcher geometry, editing, dialogs and display lifecycle."""

import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest

from src.config import Config
from src.ui import launcher
from src.ui.launcher import Launcher
from src.ui.launcher_view import (
    MIN_COMPILER_HEIGHT,
    MIN_LOG_HEIGHT,
    MIN_PANEL_WIDTH,
    MIN_PROGRAM_HEIGHT,
    LauncherView,
)
from src.ui.launcher_widgets import ACCENT, BORDER, Entry, FormUI, Value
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


def test_config_selector_and_generator_have_separate_headings(app, monkeypatch):
    view = app.view
    draw_text = Mock(wraps=view.ui.text)
    monkeypatch.setattr(view.ui, "text", draw_text)
    view.draw(pygame.display.get_surface())
    labels = [call.args[0] for call in draw_text.call_args_list]
    assert "Config file" in labels and "Config generator" in labels
    assert not any("optional YAML" in label for label in labels)
    assert view.ui.entries[app.variables["config"]].rect.bottom < view.generator_rect.top
    assert view.generator_rect.contains(view.content)
    assert all(view.generator_rect.contains(rect) for rect in view.section_tabs.values())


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
    assert view.ui.focus.variable is app.variables["output"]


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


@pytest.mark.parametrize("choices", [(1, 2, 3, 4), ("LRU", "RANDOM")])
@pytest.mark.parametrize("focused", [False, True])
def test_dropdown_gray_is_limited_to_arrow_button(app, choices, focused):
    ui = FormUI()
    surface = pygame.Surface((320, 120))
    variable = Value(choices[0])
    rect = pygame.Rect(20, 20, 280, 34)
    ui.begin(surface)
    entry = ui.field(variable, rect, choices)
    if focused:
        ui.select(entry)
        ui.field(variable, rect, choices)
    assert surface.get_at((rect.right - 6, rect.y + 5)) == pygame.Color("#e0e0e0")
    assert surface.get_at((rect.x + 4, rect.y + 5)) == pygame.Color("white")
    assert surface.get_at((rect.right - 1, rect.centery)) == pygame.Color(
        ACCENT if focused else BORDER
    )
    plain = pygame.Rect(20, 72, 280, 34)
    ui.field(Value("text"), plain)
    assert surface.get_at((plain.right - 6, plain.y + 5)) == pygame.Color("white")
    ui.handle(
        pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(rect.right - 10, rect.centery))
    )
    assert ui.dropdown == (entry, choices)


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


def test_native_picker_accepts_unicode_and_spaces(app, tmp_path, monkeypatch):
    folder = tmp_path / "中文 folder"
    folder.mkdir()
    source = folder / "hello world.c"
    source.write_text("int main(void) { return 0; }", encoding="utf-8")
    calls = []

    def choose(initial, **options):
        calls.append((initial, options))
        return Mock(poll=lambda: str(source))

    monkeypatch.setattr(launcher, "FileDialog", choose)
    app._browse("program", False)
    assert app.variables["program"].get() == ""
    app._poll()
    assert app.variables["program"].get() == str(source)
    assert calls == [
        (
            str(tmp_path),
            {
                "directory": False,
                "suffixes": (".c", ".s", ".elf"),
                "parent_bounds": (
                    *pygame.display.get_window_position(),
                    *pygame.display.get_window_size(),
                ),
            },
        )
    ]
    app.view.draw(pygame.display.get_surface())


def test_each_picker_uses_current_launcher_position_and_size(app, monkeypatch):
    positions = iter([(50, 100), (900, 300)])
    sizes = iter([(1120, 860), (820, 620)])
    monkeypatch.setattr(pygame.display, "get_window_position", lambda: next(positions))
    monkeypatch.setattr(pygame.display, "get_window_size", lambda: next(sizes))
    picker = Mock(side_effect=lambda *args, **kwargs: Mock(poll=lambda: ""))
    monkeypatch.setattr(launcher, "FileDialog", picker)
    app._browse("program", False)
    app._poll()
    app._browse("output", True)
    assert [call.kwargs["parent_bounds"] for call in picker.call_args_list] == [
        (50, 100, 1120, 860),
        (900, 300, 820, 620),
    ]
    app._poll()
    assert app.dialog is None


def test_native_picker_cancel_preserves_existing_config(app, tmp_path, monkeypatch):
    path = tmp_path / "config.yaml"
    path.write_text("existing")
    app.variables["config"].set(str(path))
    monkeypatch.setattr(launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: ""))
    app.save_yaml()
    app._poll()
    app.load_yaml()
    app._poll()
    assert path.read_text() == "existing"
    assert app.variables["config"].get() == str(path)


def test_native_folder_picker_and_cancel(app, tmp_path, monkeypatch):
    selected = str(tmp_path / "new output")
    monkeypatch.setattr(launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: selected))
    app._browse("output", True)
    app._poll()
    assert app.variables["output"].get() == selected
    monkeypatch.setattr(launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: ""))
    app._browse("output", True)
    app._poll()
    assert app.variables["output"].get() == selected


def test_native_picker_error_shows_message_and_keeps_launcher_usable(app, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("Tk display unavailable")

    monkeypatch.setattr(launcher, "FileDialog", fail)
    app._browse("program", False)
    assert app.variables["program"].get() == ""
    assert app.message == ("File dialog failed", "Tk display unavailable")
    app.view.draw(pygame.display.get_surface())
    app.view.dismiss_message()
    app.view.draw(pygame.display.get_surface())


def test_native_picker_does_not_open_while_compiling(app, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("A picker must not open while compiling")

    monkeypatch.setattr(launcher, "FileDialog", unexpected)
    app.busy = True
    app._browse("program", False)
    app.load_yaml()
    app.save_yaml()


def test_pending_picker_keeps_redrawing_and_blocks_duplicate_actions(app, monkeypatch):
    job = Mock(poll=lambda: None)
    factory = Mock(return_value=job)
    monkeypatch.setattr(launcher, "FileDialog", factory)
    app._browse("program", False)
    for _ in range(3):
        app._poll()
        app.view.draw(pygame.display.get_surface())
    assert app.dialog is job and app.message is None
    app._browse("output", True)
    app.compile()
    app.run()
    factory.assert_called_once()
    assert not app.busy
    app.view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE))
    job.cancel.assert_called_once()
    assert app.dialog is None and app.variables["program"].get() == ""


def test_close_cleans_up_pending_picker(app, monkeypatch):
    job = Mock(poll=lambda: None)
    monkeypatch.setattr(launcher, "FileDialog", lambda *args, **kwargs: job)
    app._browse("program", False)
    app.close()
    job.cancel.assert_called_once()
    assert app.dialog is None and app.closed


def test_worker_failure_returns_to_launcher(app, monkeypatch):
    job = Mock()
    job.poll.side_effect = RuntimeError("dialog process failed")
    monkeypatch.setattr(launcher, "FileDialog", lambda *args, **kwargs: job)
    app._browse("program", False)
    app._poll()
    assert app.dialog is None
    assert app.message == ("File dialog failed", "dialog process failed")
    job.cancel.assert_called_once()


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
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            "import src.ui.launcher, sys; assert 'tkinter' not in sys.modules",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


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
    point = view.log_divider.center
    click(view, point)
    view.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(point[0], point[1] - 80)))
    view.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=point))
    view.draw(surface)
    assert view.log_rect.height == original + 80


def drag_divider(view, rect, dx=0, dy=0):
    point = rect.center
    click(view, point)
    target = (point[0] + dx, point[1] + dy)
    view.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=target))
    view.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=target))
    assert view.drag is None


def test_middle_divider_resizes_both_columns_and_actions(app):
    view = app.view
    surface = pygame.Surface((1120, 860))
    view.draw(surface)
    old_width = view.config_panel.w
    old_right = view.build_panel.w
    app.variables["program"].set("keep/main.c")
    drag_divider(view, view.column_divider, dx=120)
    view.draw(surface)
    assert view.config_panel.w == old_width + 120
    assert view.build_panel.w == old_right - 120
    assert view.column_divider.left == view.config_panel.right
    assert view.column_divider.right == view.build_panel.left
    assert view.action_rects["Defaults"].right <= view.config_panel.right
    assert view.action_rects["Compile"].left >= view.build_panel.left
    assert app.variables["program"].get() == "keep/main.c"
    ratio = view.column_ratio
    view.draw(pygame.Surface((1440, 900)))
    assert view.config_panel.w == round((1440 - 56) * ratio)


def test_upper_divider_resizes_program_and_compiler_only(app):
    view = app.view
    surface = pygame.Surface((1120, 860))
    view.draw(surface)
    old_compiler = view.compiler_rect.copy()
    old_config = view.content.copy()
    old_log = view.log_rect.copy()
    drag_divider(view, view.program_divider, dy=80)
    view.draw(surface)
    assert view.program_rect.h == MIN_PROGRAM_HEIGHT + 80
    assert view.compiler_rect.top == old_compiler.top + 80
    assert view.compiler_rect.h == old_compiler.h - 80
    assert view.content == old_config and view.log_rect == old_log
    view.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(0, 0)))
    view.draw(surface)
    assert view.program_rect.h == MIN_PROGRAM_HEIGHT + 80


@pytest.mark.parametrize("direction", [-1, 1])
@pytest.mark.parametrize("size", [(820, 620), (1120, 860), (1440, 900)])
def test_dividers_clamp_to_usable_panel_sizes(app, size, direction):
    view = app.view
    surface = pygame.Surface(size)
    view.draw(surface)
    drag_divider(view, view.column_divider, dx=direction * 10000)
    view.draw(surface)
    drag_divider(view, view.program_divider, dy=direction * 10000)
    view.draw(surface)
    drag_divider(view, view.log_divider, dy=-direction * 10000)
    view.draw(surface)
    assert view.config_panel.w >= MIN_PANEL_WIDTH
    assert view.build_panel.w >= MIN_PANEL_WIDTH
    assert view.program_rect.h >= MIN_PROGRAM_HEIGHT
    assert view.compiler_rect.h >= MIN_COMPILER_HEIGHT
    assert view.log_rect.h >= MIN_LOG_HEIGHT
    for rect in (view.program_rect, view.compiler_rect, view.log_rect):
        assert view.build_panel.contains(rect)
    assert view.program_rect.bottom == view.program_divider.top
    assert view.program_divider.bottom == view.compiler_rect.top
    assert view.compiler_rect.bottom == view.log_divider.top
    assert view.log_divider.bottom == view.log_rect.top
    for key in ("program", "output"):
        assert view.program_rect.contains(view.ui.entries[app.variables[key]].rect)
    assert all(view.config_panel.contains(rect) for rect in view.section_tabs.values())


def test_resizing_window_after_drag_preserves_valid_layout(app):
    view = app.view
    surface = pygame.Surface((1440, 900))
    view.draw(surface)
    drag_divider(view, view.column_divider, dx=200)
    view.draw(surface)
    drag_divider(view, view.program_divider, dy=180)
    view.draw(surface)
    view.draw(pygame.Surface((820, 620)))
    assert view.config_panel.w >= MIN_PANEL_WIDTH
    assert view.build_panel.w >= MIN_PANEL_WIDTH
    assert view.compiler_rect.h >= MIN_COMPILER_HEIGHT
    assert view.log_rect.h >= MIN_LOG_HEIGHT
    assert view.build_panel.contains(view.compiler_rect)
    assert view.build_panel.contains(view.log_rect)


def test_config_tabs_stay_fixed_and_compiler_remains_visible(app):
    view = app.view
    surface = pygame.display.get_surface()
    view.draw(surface)
    click(view, view.section_tabs["instruction"].center)
    view.draw(surface)
    assert view.section == "instruction"
    assert view.section_tabs["system"].left == view.config_panel.left
    assert view.section_tabs["instruction"].bottom == view.content.top
    assert view.compiler_content.left > view.content.right
    assert view.ui.entries[app.variables["cc"]].rect.left > view.content.right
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
    column_width = (view.content.w - 32) // view.instruction_columns
    for index, (key, variable) in enumerate(fields):
        label_left = view.content.x + 16 + (index % view.instruction_columns) * column_width
        entry = view.ui.entries[variable]
        assert label_left + view.ui.font.size(key)[0] + 16 <= entry.rect.left
        assert entry.rect.width >= 60


@pytest.mark.parametrize("size", [(820, 620), (1120, 860), (1440, 900)])
def test_split_panel_ownership_and_tab_bounds(app, size):
    view = app.view
    view.draw(pygame.Surface(size))
    assert view.config_panel.right < view.build_panel.left
    assert view.config_panel.contains(view.ui.entries[app.variables["config"]].rect)
    for key in ("program", "output"):
        assert view.build_panel.contains(view.ui.entries[app.variables[key]].rect)
    for label in ("Load Config", "Save Config", "Defaults"):
        assert view.action_rects[label].right <= view.config_panel.right
    for label in ("Compile", "Run"):
        assert view.action_rects[label].left >= view.build_panel.left
    assert view.build_panel.contains(view.log_rect)
    previous = None
    for rect in view.section_tabs.values():
        assert view.config_panel.contains(rect)
        if previous:
            assert previous.right == rect.left
        previous = rect


def test_compiler_and_config_scroll_independently(app, monkeypatch):
    view = app.view
    surface = pygame.Surface((820, 620))
    view.switch(section="instruction")
    view.draw(surface)
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.compiler_content.center)
    view.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-2))
    view.draw(surface)
    assert view.compiler_scroll == 88 and view.scroll == 0
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.content.center)
    view.handle(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
    view.draw(surface)
    assert view.scroll == 44 and view.compiler_scroll == 88
    view.switch(section="cache")
    view.draw(surface)
    assert view.scroll == 0 and view.compiler_scroll == 88


def test_page_keys_scroll_hovered_panel(app, monkeypatch):
    view = app.view
    surface = pygame.Surface((820, 620))
    view.switch(section="instruction")
    view.draw(surface)
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.compiler_content.center)
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_PAGEDOWN, mod=0))
    view.draw(surface)
    compiler_scroll = view.compiler_scroll
    assert compiler_scroll == view.compiler_content.h and view.scroll == 0
    monkeypatch.setattr(pygame.mouse, "get_pos", lambda: view.content.center)
    view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_PAGEDOWN, mod=0))
    view.draw(surface)
    assert view.scroll == view.content.h and view.compiler_scroll == compiler_scroll


def test_compiler_scrollbar_drag_does_not_scroll_config(app):
    view = app.view
    surface = pygame.Surface((820, 620))
    view.draw(surface)
    point = (view.compiler_content.right - 8, view.compiler_content.y + 10)
    click(view, point)
    assert view.drag[0] == "compiler"
    view.handle(pygame.event.Event(pygame.MOUSEMOTION, pos=(point[0], point[1] + 40)))
    view.handle(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=point))
    view.draw(surface)
    assert view.compiler_scroll > 0 and view.scroll == 0


def test_tab_reveals_compiler_fields_without_scrolling_config(app):
    view = app.view
    surface = pygame.Surface((820, 620))
    view.draw(surface)
    view.ui.select(view.ui.entries[app.variables["python"]])
    for _ in range(len(launcher.PATH_FIELDS) - 1):
        view.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_TAB, mod=0))
        view.draw(surface)
        assert view.compiler_content.contains(view.ui.focus.rect)
        assert view.scroll == 0
    assert view.ui.focus.variable is app.variables["copyright"]


def test_action_buttons_dispatch_to_original_callbacks(app, monkeypatch):
    actions = []
    for name in ("load_yaml", "save_yaml", "reset_config", "compile", "run"):
        monkeypatch.setattr(app, name, lambda action=name: actions.append(action))
    view = app.view
    view.draw(pygame.Surface((820, 620)))
    for label in ("Load Config", "Save Config", "Defaults", "Compile", "Run"):
        click(view, view.action_rects[label].center)
    assert actions == ["load_yaml", "save_yaml", "reset_config", "compile", "run"]
