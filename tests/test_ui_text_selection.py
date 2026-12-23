"""Read-only text selection and shared Cut / Copy / Paste editing."""

import pygame
import pytest

from src.config import Config
from src.ui.app import App
from src.ui.edit_menu import EditMenu
from src.ui.launcher_widgets import Entry, FormUI, Value
from src.ui.system_layout_view import SystemLayoutView
from src.ui.text_selection import SELECTION_BG, TextSelection
from src.ui.theme import draw_text
from src.ui.window import handle_event
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401
from tests.test_ui_stdin import waiting_app


@pytest.fixture
def clipboard(monkeypatch):
    data = [""]
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: data[0])
    monkeypatch.setattr(pygame.scrap, "put_text", lambda text: data.__setitem__(0, text))
    return data


def mouse(kind, pos, button=1):
    return pygame.event.Event(kind, pos=pos, button=button)


def key(key, mod=pygame.KMOD_CTRL):
    return pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod)


def test_visible_multiline_selection_copy_and_invalidated_on_update(canvas, clipboard):  # noqa: F811
    surface, fonts = canvas
    selection = TextSelection()

    def draw(second="second line"):
        surface.fill("black")
        with selection.capture(surface):
            draw_text(surface, fonts.small, "first line", (10, 10))
            draw_text(surface, fonts.small, second, (10, 30))

    draw()
    selection.mouse_down((10, 12))
    selection.mouse_move((200, 32))
    selection.mouse_up((200, 32))
    assert selection.text() == "first line\nsecond line"
    draw()
    assert surface.get_at((10, 10))[:3] == SELECTION_BG
    selection.key(pygame.K_c, pygame.KMOD_CTRL)
    assert clipboard[0] == "first line\nsecond line"
    selection.key(pygame.K_x, pygame.KMOD_CTRL)
    selection.key(pygame.K_v, pygame.KMOD_CTRL)
    assert selection.text() == clipboard[0]
    draw("updated")
    assert selection.text() == "" and not selection.dragging


def test_selection_is_confined_to_panel_and_visible_text(canvas):  # noqa: F811
    surface, fonts = canvas
    selection = TextSelection()
    with selection.capture(surface):
        surface.set_clip((0, 0, 200, 100))
        draw_text(surface, fonts.small, "visible left", (10, 10))
        draw_text(surface, fonts.small, "hidden below", (10, 200))
        surface.set_clip((200, 0, 200, 100))
        draw_text(surface, fonts.small, "other panel", (210, 10))
        surface.set_clip(None)
    selection.mouse_down((10, 12))
    selection.mouse_up((600, 70))
    assert selection.text() == "visible left"
    assert len(selection.runs) == 2


@pytest.mark.parametrize("readonly", [False, True])
def test_entry_drag_cut_copy_paste_and_disabled_actions(canvas, clipboard, readonly):  # noqa: F811
    _, fonts = canvas
    entry = Entry(Value("abcdef"))
    entry.readonly = readonly
    entry.font, entry.origin = fonts.small, (10, 10)
    entry.place((10 + fonts.small.size("a")[0], 10))
    entry.drag_to((10 + fonts.small.size("abcd")[0], 10))
    entry.dragging = False
    assert entry.selection_text() == "bcd"
    clipboard[0] = "XYZ"
    menu = EditMenu()
    menu.open((20, 20), entry)
    assert menu.enabled == (not readonly, True, not readonly)
    assert [label.split()[0] for label in menu.labels] == ["Cut", "Copy", "Paste"]
    menu.activate(1)
    assert clipboard[0] == "bcd"
    entry.key(key(pygame.K_x))
    assert entry.variable.get() == ("abcdef" if readonly else "aef")
    clipboard[0] = "XYZ"
    entry.key(key(pygame.K_v))
    assert entry.variable.get() == ("abcdef" if readonly else "aXYZef")


def test_menu_empty_selection_gray_and_keyboard_noop(canvas, clipboard):  # noqa: F811
    surface, fonts = canvas
    selection = TextSelection()
    menu = EditMenu()
    menu.open((surface.get_width() - 1, surface.get_height() - 1), selection)
    menu.draw(surface, fonts.small)
    assert surface.get_rect().contains(menu.rect)
    assert menu.enabled == (False, False, False)
    pixels = {
        surface.get_at((x, y))[:3]
        for x in range(menu.rect.x + 5, menu.rect.right - 5)
        for y in range(menu.rect.y + 3, menu.rect.y + 25)
    }
    assert (180, 180, 180) in pixels
    assert menu.handle(key(pygame.K_x)) and menu.opened
    assert clipboard[0] == ""
    menu.handle(key(pygame.K_ESCAPE, 0))
    assert not menu.opened


@pytest.mark.parametrize("position", [(20, 20), (1260, 20), (20, 700), (1260, 700)])
def test_menu_hover_matches_pointer_after_edge_clamp(canvas, clipboard, position):  # noqa: F811
    surface, fonts = canvas
    entry = Entry(Value("selected"))
    entry.anchor = 0
    clipboard[0] = "paste"
    menu = EditMenu()
    menu.draw(surface, fonts.small)  # Cache this window's geometry before opening.
    menu.open(position, entry)
    expected = (position[1] - menu.rect.y) // 28
    assert menu.index == expected
    menu.draw(surface, fonts.small)
    assert menu.index == expected
    assert surface.get_at((menu.rect.x + 4, menu.rect.y + expected * 28 + 12))[:3] == (
        213,
        229,
        245,
    )
    for index in range(3):
        pointer = (menu.rect.x + 8, menu.rect.y + index * 28 + 12)
        menu.handle(mouse(pygame.MOUSEMOTION, pointer))
        menu.draw(surface, fonts.small)
        assert menu.index == index
    menu.handle(mouse(pygame.MOUSEMOTION, (menu.rect.right + 5, menu.rect.y)))
    menu.draw(surface, fonts.small)
    assert menu.index is None
    for index in range(3):
        assert surface.get_at((menu.rect.x + 4, menu.rect.y + index * 28 + 12))[:3] == (
            245,
            245,
            245,
        )


def test_menu_reopen_before_redraw_uses_new_hitbox(canvas, clipboard):  # noqa: F811
    surface, fonts = canvas
    entry = Entry(Value("selected"))
    entry.anchor = 0
    menu = EditMenu()
    menu.open((20, 20), entry)
    menu.draw(surface, fonts.small)
    old = menu.rect.copy()
    menu.close()
    menu.open((700, 500), entry)
    assert not menu.rect.colliderect(old)
    pointer = (menu.rect.x + 15, menu.rect.y + 40)
    menu.handle(mouse(pygame.MOUSEMOTION, pointer))
    assert menu.index == 1
    menu.handle(mouse(pygame.MOUSEBUTTONDOWN, pointer))
    assert clipboard[0] == "selected" and entry.variable.get() == "selected"
    assert not menu.opened


def test_menu_keyboard_selection_survives_draw_until_mouse_moves(canvas, clipboard):  # noqa: F811
    surface, fonts = canvas
    entry = Entry(Value("read only"))
    entry.readonly, entry.anchor = True, 0
    menu = EditMenu()
    menu.open((20, 20), entry)
    menu.draw(surface, fonts.small)
    menu.handle(key(pygame.K_DOWN, 0))
    menu.draw(surface, fonts.small)
    assert menu.index == 1  # Skip disabled Cut and keep keyboard focus while drawing.
    menu.handle(mouse(pygame.MOUSEMOTION, (menu.rect.x + 8, menu.rect.y + 70)))
    menu.draw(surface, fonts.small)
    assert menu.index == 2
    assert surface.get_at((menu.rect.x + 4, menu.rect.y + 70))[:3] == (245, 245, 245)
    menu.handle(key(pygame.K_RETURN, 0))
    assert menu.opened and clipboard[0] == ""


def test_menu_hover_recomputed_when_window_resizes(canvas, clipboard):  # noqa: F811
    surface, fonts = canvas
    entry = Entry(Value("selected"))
    entry.anchor = 0
    clipboard[0] = "paste"
    menu = EditMenu()
    menu.open((200, 280), entry)
    menu.draw(surface, fonts.small)
    assert menu.index == 0
    menu.draw(pygame.Surface((400, 300)), fonts.small)
    assert menu.index == 2
    menu.handle(pygame.event.Event(pygame.WINDOWLEAVE))
    menu.draw(surface, fonts.small)
    assert menu.index is None and menu.opened


def test_app_readonly_selection_right_click_and_no_storage_mutation(canvas, clipboard):  # noqa: F811
    app = App(make_system([NOP] * 64 + EXIT))
    app.workspace.select("IMEM")
    app.draw(*canvas)
    run = next(r for r in app.text_selection.runs if r.text.startswith("00000000"))
    before = snapshot(app.system)
    handle_event(app, mouse(pygame.MOUSEBUTTONDOWN, run.rect.topleft))
    end = (run.rect.right, run.rect.centery)
    handle_event(app, mouse(pygame.MOUSEMOTION, end))
    handle_event(app, mouse(pygame.MOUSEBUTTONUP, end))
    assert app.text_selection.text().startswith("00000000")
    handle_event(app, mouse(pygame.MOUSEBUTTONDOWN, run.rect.center, 3))
    assert app.edit_menu.enabled == (False, True, False)
    app.draw(*canvas)
    area = app.edit_menu.rect
    handle_event(app, mouse(pygame.MOUSEBUTTONDOWN, (area.x + 15, area.y + 40)))
    assert clipboard[0].startswith("00000000")
    assert snapshot(app.system) == before and not app.running
    assert app.handle_key(pygame.K_v, pygame.KMOD_CTRL)
    assert snapshot(app.system) == before


def test_go_field_menu_paste_then_cut_and_copy(canvas, clipboard):  # noqa: F811
    app = App(make_system([NOP] * 64 + EXIT))
    app.workspace.select("DMEM")
    app.draw(*canvas)
    control = app.memory_panel.goto
    clipboard[0] = "80000020"
    handle_event(app, mouse(pygame.MOUSEBUTTONDOWN, control.field.center, 3))
    assert app.edit_menu.enabled == (False, False, True)
    handle_event(app, key(pygame.K_v))
    assert control.value.get() == "80000020"
    app.handle_key(pygame.K_a, pygame.KMOD_CTRL)
    handle_event(app, mouse(pygame.MOUSEBUTTONDOWN, control.field.center, 3))
    assert app.edit_menu.enabled == (True, True, True)
    handle_event(app, key(pygame.K_x))
    assert clipboard[0] == "80000020" and control.value.get() == ""
    assert app.system.cycle == 0


def test_terminal_input_uses_shared_clipboard_without_submitting(canvas, clipboard):  # noqa: F811
    app = waiting_app(canvas)
    editor = app.terminal_panel.input
    clipboard[0] = "hello"
    app.handle_click(editor.field.center)
    app.handle_key(pygame.K_v, pygame.KMOD_CTRL)
    assert editor.text == "hello"
    app.handle_key(pygame.K_a, pygame.KMOD_CTRL)
    app.handle_key(pygame.K_x, pygame.KMOD_CTRL)
    assert editor.text == "" and clipboard[0] == "hello"
    assert not app.system.console.input_buffers


def test_form_readonly_field_and_static_labels(canvas, clipboard):  # noqa: F811
    surface, _ = canvas
    ui = FormUI()
    variable = Value("read only capacity")
    ui.begin(surface)
    entry = ui.field(variable, (10, 10, 250, 34), readonly=True)
    ui.text("Build log error", (10, 70))
    ui.finish()
    ui.handle(mouse(pygame.MOUSEBUTTONDOWN, (18, 20)))
    end = (18 + ui.font.size(variable.get())[0], 20)
    ui.handle(mouse(pygame.MOUSEMOTION, end))
    ui.handle(mouse(pygame.MOUSEBUTTONUP, end))
    assert entry.selection_text() == variable.get()
    ui.handle(mouse(pygame.MOUSEBUTTONDOWN, (50, 20), 3))
    assert ui.edit_menu.enabled == (False, True, False)
    ui.handle(key(pygame.K_c))
    assert clipboard[0] == variable.get()
    ui.handle(mouse(pygame.MOUSEBUTTONDOWN, (10, 72)))
    ui.handle(mouse(pygame.MOUSEMOTION, (200, 72)))
    ui.handle(mouse(pygame.MOUSEBUTTONUP, (200, 72)))
    ui.handle(key(pygame.K_c))
    assert clipboard[0] == "Build log error"


def test_layout_scaled_document_selection(canvas, clipboard):  # noqa: F811
    _, fonts = canvas
    view = SystemLayoutView(Config())
    surface = pygame.Surface((850, 600))
    view.draw(surface)
    run = next(r for r in view.ui.selection.runs if r.text == "System architecture")
    view.handle(mouse(pygame.MOUSEBUTTONDOWN, run.rect.topleft), 600)
    view.handle(mouse(pygame.MOUSEBUTTONUP, (run.rect.right, run.rect.centery)), 600)
    view.handle(key(pygame.K_c), 600)
    assert clipboard[0] == "System architecture"
    view.draw(surface)
    assert view.ui.selection.text() == "System architecture"
    view.scroll = 200
    view.draw(surface)
    assert not view.ui.selection.text()
