"""Go to positions the exact address/set at the top without searching storage."""

import pygame
import pytest

from src.ui.app import App
from src.ui.goto_control import GOTO_HEIGHT, GoToControl
from src.ui.window import handle_event
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import canvas, snapshot  # noqa: F401
from tests.test_ui_cache_follow import app, request  # noqa: F401
from tests.test_ui_storage import storage_snapshot


@pytest.mark.parametrize("address", [0, 7, 124, 799])
def test_imem_exact_top_survives_draw_resize_and_pc_change(canvas, address):  # noqa: F811
    system = make_system([NOP] * 200 + EXIT)
    ui = App(system)
    panel = ui.imem_panel
    panel.go_to("Address", address)
    system.harts[0].pc = 20
    before = snapshot(system)
    for size in [(600, 400), (300, 700)]:
        panel.draw(canvas[0], canvas[1], pygame.Rect(0, 0, *size))
        assert panel.row(panel.position.top)[0] == address // 4 * 4
        assert not panel.follow_pc
    assert snapshot(system) == before
    panel.home(0)
    assert panel.follow_pc


def test_imem_invalid_keeps_position():
    panel = App(make_system([NOP] * 32 + EXIT)).imem_panel
    panel.go_to("Address", 20)
    for address in [-1, 0x1000, 0x80000000, 0x100000000]:
        with pytest.raises(ValueError):
            panel.go_to("Address", address)
        assert panel.row(panel.position.top)[0] == 20


@pytest.mark.parametrize("offset", [0, 7, 100, 1023])
def test_dmem_exact_top_survives_multicolumn_resize(offset):
    panel = App(make_system(EXIT)).memory_panel
    address = panel.base + offset
    panel.go_to("Address", address)
    for size in [(300, 300), (960, 500), (760, 480)]:
        panel.resize(pygame.Rect(0, 0, *size))
        assert panel.rows()[0][0] == address // 4 * 4
    for invalid in [panel.base - 1, panel.system.dmem.end_address]:
        with pytest.raises(ValueError):
            panel.go_to("Address", invalid)
        assert panel.rows()[0][0] == address // 4 * 4
    panel.go_to("Address", panel.system.dmem.end_address - 1)
    assert len(panel.rows()) == 1


def test_cache_exact_set_way_zero_no_follow_or_mutation(app, canvas):  # noqa: F811
    panel = app.cache_panels[0]
    config = panel.cache.config
    last = config.num_sets - 1
    before = storage_snapshot(app.system)
    panel.valid_only = True
    panel.go_to("Set", last)
    for size in [(760, 240), (600, 400)]:
        panel.draw(*canvas, pygame.Rect(0, 0, *size), request(0), True)
        assert panel.rows()[panel.offset][:2] == (last, 0)
        assert not panel.follow_events and not panel.valid_only
    assert app.cache_panels[1].offset == 0
    assert storage_snapshot(app.system) == before
    for mode, value in [("Set", -1), ("Set", config.num_sets), ("Address", 1 << 32)]:
        with pytest.raises(ValueError):
            panel.go_to(mode, value)
        assert panel.rows()[panel.offset][:2] == (last, 0)
    panel.home()
    assert panel.follow_events


def test_positioning_does_not_read_or_scan_storage(app, monkeypatch):  # noqa: F811
    def forbidden(*args, **kwargs):
        raise AssertionError("Go to must not scan/read storage")

    class NoScan(list):
        __iter__ = forbidden

    panel = app.cache_panels[0]
    monkeypatch.setattr(panel.cache, "sets", NoScan(panel.cache.sets))
    monkeypatch.setattr(app.system.dmem, "peek", forbidden)
    monkeypatch.setattr(app.system.imem, "peek", forbidden)
    panel.go_to("Set", 10)
    assert panel.offset == 20
    panel.go_to("Set", 11)
    assert panel.offset == 22
    app.memory_panel.go_to("Address", app.memory_panel.base + 40)
    app.imem_panel.go_to("Address", 0)


@pytest.mark.parametrize(
    "mode,raw,expected",
    [
        ("Address", "100", 0x100),
        ("Address", "0X80000007", 0x80000007),
        ("Address", "ff", 255),
        ("Set", "10", 10),
        ("Set", "0", 0),
        ("Set", "010", 10),
        ("Set", " 31 ", 31),
    ],
)
def test_input_notation(mode, raw, expected):
    calls = []
    control = GoToControl(lambda mode, value: calls.append((mode, value)), mode=mode)
    control.value.set(raw)
    control.submit()
    assert calls == [(mode, expected)] and not control.error


@pytest.mark.parametrize("raw", ["0x10", "0X10", "0b10", "0o10", "ff", "1_0", "1.5"])
def test_set_input_rejects_non_decimal_notation(raw):
    calls = []
    control = GoToControl(lambda *args: calls.append(args), mode="Set")
    control.value.set(raw)
    control.submit()
    assert control.error == "Invalid decimal set"
    assert not calls


@pytest.mark.parametrize("mode", ["Address", "Set"])
@pytest.mark.parametrize("raw", ["", "  ", "-1", "+4", "xyz", "0x"])
def test_invalid_input_does_not_navigate(raw, mode):
    calls = []
    control = GoToControl(lambda *args: calls.append(args), mode=mode)
    control.value.set(raw)
    control.submit()
    assert control.error and not calls


@pytest.mark.parametrize("page", ["IMEM", "DMEM", 0])
def test_app_typing_enter_click_and_focus_routing(app, canvas, page):  # noqa: F811
    app.workspace.select(page)
    app.draw(*canvas)
    panel = (
        app.imem_panel
        if page == "IMEM"
        else app.memory_panel
        if page == "DMEM"
        else app.cache_panels[0]
    )
    control = panel.goto
    assert control.field.w > 0
    app.handle_click(control.field.center)
    assert control.editing
    before = snapshot(app.system)
    for key in [pygame.K_r, pygame.K_SPACE, pygame.K_p, pygame.K_v]:
        assert app.handle_key(key)
    assert snapshot(app.system) == before
    app.input_text("ff")
    app.handle_key(pygame.K_a, pygame.KMOD_CTRL)
    app.input_text({"IMEM": "0", "DMEM": "80000010", 0: "1"}[page])
    app.handle_key(pygame.K_RETURN)
    assert not control.error and not control.focused and not app.running
    assert snapshot(app.system) == before
    app.handle_click(control.field.center)
    app.handle_key(pygame.K_a, pygame.KMOD_CTRL)
    app.handle_key(pygame.K_BACKSPACE)
    app.input_text({"IMEM": "4", "DMEM": "80000020", 0: "2"}[page])
    app.handle_click(control.button.center)
    assert not control.error and not control.focused
    if page == "IMEM":
        assert panel.row(panel.position.top)[0] == 4
    elif page == "DMEM":
        assert panel.rows()[0][0] == 0x80000020
    else:
        assert panel.rows()[panel.offset][:2] == (2, 0)
    app.handle_click(control.field.center)
    app.workspace.select("BUS")
    if page == 0:
        app.workspace.select(1)
    app.draw(*canvas)
    assert not control.focused


def test_cache_set_only_and_enter(app, canvas):  # noqa: F811
    app.workspace.select(0)
    app.draw(*canvas)
    panel = app.cache_panels[0]
    control = panel.goto
    app.handle_click(control.selector.center)
    assert control.mode == "Set" and not control.focused
    assert not hasattr(control, "opened")
    app.handle_click(control.field.center)
    app.input_text("17")
    app.handle_key(pygame.K_RETURN)
    app.draw(*canvas)
    assert panel.rows()[panel.offset][:2] == (17, 0)
    app.handle_key(pygame.K_HOME)
    assert panel.follow_events
    app.handle_click(control.field.center)
    app.blur_goto()
    assert not control.focused
    app.reset()
    assert control.value.get() == ""


@pytest.mark.parametrize("mode", ["Address", "Set"])
@pytest.mark.parametrize("width", [280, 460, 900])
@pytest.mark.parametrize("font_size", [14, 22, 28])
def test_button_fits_full_text_and_stays_at_right(canvas, mode, width, font_size):  # noqa: F811
    from types import SimpleNamespace

    from src.ui.theme import TEXT

    surface, _ = canvas
    fonts = SimpleNamespace(small=pygame.font.Font(None, font_size))
    control = GoToControl(lambda *args: None, mode=mode)
    rect = pygame.Rect(10, 10, width, GOTO_HEIGHT)
    control.value.set("12345678" * 8)
    control.draw(surface, fonts, rect)
    assert control.button.right == rect.right
    assert control.field.right < control.button.left
    text = fonts.small.render("Go", True, TEXT)
    assert control.button.w >= text.get_width() + 16
    # Compare the exact pixels of the full, centered label (never ellipsized).
    expected = pygame.Surface(control.button.size)
    from src.ui.theme import BORDER, PANEL

    expected.fill(PANEL)
    pygame.draw.rect(expected, BORDER, expected.get_rect(), 1)
    expected.blit(text, text.get_rect(center=expected.get_rect().center))
    assert pygame.image.tobytes(surface.subsurface(control.button), "RGB") == pygame.image.tobytes(
        expected, "RGB"
    )


def test_clipboard_and_focus_loss(app, canvas, monkeypatch):  # noqa: F811
    app.workspace.select("DMEM")
    app.draw(*canvas)
    control = app.memory_panel.goto
    app.handle_click(control.field.center)
    monkeypatch.setattr(pygame.scrap, "get_text", lambda: "80000044")
    app.handle_key(pygame.K_v, pygame.KMOD_CTRL)
    assert control.value.get() == "80000044"
    app.handle_key(pygame.K_RETURN)
    assert app.memory_panel.rows()[0][0] == 0x80000044
    app.handle_click(control.field.center)
    assert handle_event(app, pygame.event.Event(pygame.WINDOWFOCUSLOST))
    assert not control.focused


@pytest.mark.parametrize("mode", ["Address", "Set"])
@pytest.mark.parametrize("error", ["", "Invalid input"])
def test_compact_control_has_no_description_row(canvas, monkeypatch, mode, error):  # noqa: F811
    from src.ui import goto_control
    from src.ui.theme import ERROR_TEXT

    surface, fonts = canvas
    surface.fill("magenta")
    texts = []
    monkeypatch.setattr(goto_control, "draw_text", lambda *args: texts.append(args[2]))
    control = GoToControl(lambda *args: None, mode=mode)
    control.value.set("12")
    control.error = error
    rect = pygame.Rect(10, 40, 400, GOTO_HEIGHT)
    control.draw(surface, fonts, rect)
    assert texts == [mode, "12"] + ([error] if error else [])
    assert control.button.bottom == control.field.bottom == rect.bottom
    assert surface.get_at((rect.x, rect.bottom))[:3] == (255, 0, 255)
    if error:
        assert surface.get_at(control.field.topleft)[:3] == ERROR_TEXT


@pytest.mark.parametrize("mode,raw", [("Set", "sas"), ("Address", "xyz")])
@pytest.mark.parametrize("width", [220, 420, 900])
def test_error_replaces_row_above_go_and_clears(canvas, monkeypatch, mode, raw, width):  # noqa: F811
    from src.ui import goto_control
    from src.ui.theme import ERROR_TEXT, LINE_HEIGHT

    surface, fonts = canvas
    control = GoToControl(lambda *args: None, mode=mode)
    rect = pygame.Rect(10, 40, width, GOTO_HEIGHT)
    control.value.set(raw)
    control.submit()
    calls = []
    monkeypatch.setattr(goto_control, "draw_text", lambda *args: calls.append(args))
    control.draw(surface, fonts, rect)
    message = calls[-1]
    assert message[2] == control.error and message[4] == ERROR_TEXT
    assert message[3] == (rect.x, rect.y - LINE_HEIGHT)
    assert message[3][0] + message[5] <= rect.right
    assert control.field.w >= 64 and control.field.right < control.button.left
    assert control.button.w >= 60
    assert control.button.right == rect.right
    previous_field = control.field.copy()
    previous_button = control.button.copy()
    control.editing = True
    control.entry.anchor = 0
    control.entry.cursor = len(raw)
    control.input_text("0")
    assert not control.error
    control.submit()
    calls.clear()
    control.draw(surface, fonts, rect)
    assert control.button.right == rect.right
    assert control.field == previous_field and control.button == previous_button
    assert [call[2] for call in calls] == [mode, "0"]


@pytest.mark.parametrize("page,raw", [("IMEM", "80000000"), ("DMEM", "0"), (0, "999999")])
def test_out_of_range_message_visible_without_moving_view(app, canvas, monkeypatch, page, raw):  # noqa: F811
    from src.ui import goto_control

    app.workspace.select(page)
    app.draw(*canvas)
    panel = (
        app.imem_panel
        if page == "IMEM"
        else app.memory_panel
        if page == "DMEM"
        else app.cache_panels[0]
    )
    control = panel.goto
    before = (
        app.imem_panel.position.top,
        app.memory_panel.page,
        app.memory_panel.row_offset,
        app.cache_panels[0].offset,
    )
    control.value.set(raw)
    control.submit()
    assert control.error
    messages = []
    monkeypatch.setattr(goto_control, "draw_text", lambda *args: messages.append(args[2]))
    app.draw(*canvas)
    assert control.error in messages
    assert before == (
        app.imem_panel.position.top,
        app.memory_panel.page,
        app.memory_panel.row_offset,
        app.cache_panels[0].offset,
    )
