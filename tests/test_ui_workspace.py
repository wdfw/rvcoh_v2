"""Tab docking, split resizing, clipping and read-only multi-Hart pages."""

import pygame
import pytest

from src.ui.app import App
from src.ui.dock_layout import TAB_HEIGHT, DockLayout, PageGroup
from src.ui.theme import BORDER, HIGHLIGHT, WINDOW_SIZE, Fonts, ellipsize
from src.ui.workspace import Workspace
from tests.test_system import EXIT, NOP, make_system
from tests.test_ui import snapshot


@pytest.fixture
def canvas(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    yield pygame.Surface(WINDOW_SIZE), Fonts()
    pygame.quit()


def assert_pages(layout, count):
    pages = [page for group in layout.groups() for page in group.pages]
    assert len(pages) == len(set(pages)) == count + 4
    assert set(pages) == {*range(count), "BUS", "IMEM", "DMEM", "Terminal"}
    assert all(group.active in group.pages for group in layout.groups())


@pytest.mark.parametrize("edge", ["left", "right", "top", "bottom"])
def test_split_then_merge_and_collapse_empty_group(edge):
    layout = DockLayout(4)
    harts, devices = layout.groups()
    layout.move_page(1, devices, edge)
    assert len(layout.groups()) == 3
    assert_pages(layout, 4)
    layout.move_page(1, harts)
    assert len(layout.groups()) == 2
    layout.move_page("BUS", harts)
    layout.move_page("Terminal", harts)
    layout.move_page("IMEM", harts)
    layout.move_page("DMEM", harts)
    assert isinstance(layout.root, PageGroup)
    assert layout.root.active == "DMEM"
    assert_pages(layout, 4)


def test_move_same_group_reorders_and_can_split_itself():
    layout = DockLayout(3)
    group = layout.groups()[0]
    layout.move_page(2, group, index=0)
    assert group.pages == [2, 0, 1]
    layout.move_page(2, group, "right")
    assert len(layout.groups()) == 3
    single = layout.focused
    layout.move_page(2, single, "bottom")
    assert len(layout.groups()) == 3
    assert_pages(layout, 3)


@pytest.mark.parametrize("count", [1, 2, 3, 4])
@pytest.mark.parametrize("size", [(1280, 720), (800, 600), (480, 320), (260, 180)])
def test_resized_pages_all_harts_read_only(canvas, count, size):
    _, fonts = canvas
    surface = pygame.Surface(size)
    app = App(make_system([NOP, *EXIT], cores=count))
    app.step()
    before = snapshot(app.system)
    for group in list(app.workspace.layout.groups()):
        for page in list(group.pages):
            app.workspace.select(page)
            app.draw(surface, fonts)
    assert snapshot(app.system) == before
    for group in app.workspace.layout.visible_groups():
        assert surface.get_rect().contains(group.rect)
        if isinstance(group.active, int):
            hart, cache, divider = app.workspace.cells(group)
            assert group.content.contains(hart) and group.content.contains(cache)
            assert not hart.colliderect(cache) and not hart.colliderect(divider)


def test_mouse_drag_tab_to_split_merge_and_resize(canvas):
    surface, fonts = canvas
    app = App(make_system(EXIT, cores=2))
    app.draw(surface, fonts)
    workspace = app.workspace
    group, devices = workspace.layout.groups()
    start = workspace.tabs(group)[1][1].center
    end = (devices.content.right - 10, devices.content.centery)
    app.handle_click(start)
    workspace.mouse_move(end)
    assert workspace.dragging
    app.draw(surface, fonts)
    workspace.mouse_up(end)
    assert len(workspace.layout.groups()) == 3 and app.selected == 1
    app.draw(surface, fonts)
    new_group = workspace.layout.focused
    workspace.last_click = (None, -1000)
    workspace.mouse_down(workspace.tabs(new_group)[0][1].center)
    workspace.mouse_move(group.content.center)
    workspace.mouse_up(group.content.center)
    assert len(workspace.layout.groups()) == 2
    app.draw(surface, fonts)
    split = workspace.layout.root
    workspace.mouse_down(split.divider.center)
    workspace.mouse_move((600, split.divider.centery))
    workspace.mouse_up((600, split.divider.centery))
    assert split.ratio < 0.7
    app.draw(surface, fonts)
    divider = workspace.cells(group)[2]
    workspace.mouse_down(divider.center)
    workspace.mouse_move((divider.centerx, divider.y - 50))
    workspace.mouse_up(divider.center)
    assert workspace.cell_ratios[1] < 0.58
    assert app.system.cycle == 0


def test_tab_switch_double_click_maximize_and_scroll(canvas, monkeypatch):
    workspace = Workspace(12)
    workspace.layout.arrange((600, 400))
    group = workspace.layout.groups()[0]
    workspace.scroll_tabs(group.rect.move(10, 10).topleft, -1)
    assert workspace.tabs(group)[0][0] == 1
    workspace.select(11)
    assert 11 in [page for page, _ in workspace.tabs(group)]
    workspace.layout.arrange((600, 400))
    position = next(rect.center for page, rect in workspace.tabs(group) if page == 11)
    monkeypatch.setattr(pygame.time, "get_ticks", lambda: 1000)
    workspace.mouse_down(position)
    workspace.mouse_up(position)
    workspace.mouse_down(position)
    assert workspace.layout.maximized is group
    assert workspace.layout.visible_groups() == [group]
    workspace.select("BUS")
    assert workspace.layout.maximized.active == "BUS"


def test_reset_preserves_docking_and_hidden_harts_keep_running(canvas):
    app = App(make_system(EXIT, cores=4))
    layout = app.workspace.layout
    group, devices = layout.groups()
    layout.move_page(3, devices, "bottom")
    layout.move_page("DMEM", group)
    structure = [list(g.pages) for g in layout.groups()]
    while not app.system.finished:
        app.step()
    assert all(hart.exited for hart in app.system.harts)
    app.reset()
    assert [g.pages for g in layout.groups()] == structure
    app.change_mode("MSI")
    assert [g.pages for g in layout.groups()] == structure


def test_ellipsis_fits_and_overflow_stays_inside_panel(canvas):
    surface, fonts = canvas
    assert ellipsize(fonts.small, "abcdef", 100) == "abcdef"
    assert ellipsize(fonts.small, "long instruction description", 80).endswith("...")
    assert fonts.small.size(ellipsize(fonts.small, "long description", 80))[0] <= 80
    assert ellipsize(fonts.small, "text", 1) == ""
    from src.ui.hart_panel import draw_hart

    app = App(make_system(EXIT))
    surface.fill((255, 0, 255))
    rect = pygame.Rect(30, 40, 180, 100)
    draw_hart(
        surface,
        fonts,
        rect,
        app.system.harts[0],
        app.previous_regs[0],
        None,
        0,
    )
    assert surface.get_at((29, 80))[:3] == (255, 0, 255)
    assert surface.get_at((210, 80))[:3] == (255, 0, 255)
    assert surface.get_at((100, 140))[:3] == (255, 0, 255)


def test_outside_drop_and_focus_loss_cancel_without_losing_pages(canvas):
    workspace = Workspace(4)
    workspace.layout.arrange(WINDOW_SIZE)
    group = workspace.layout.groups()[0]
    workspace.mouse_down(workspace.tabs(group)[1][1].center)
    workspace.mouse_move((-20, -20))
    workspace.mouse_up((-20, -20))
    assert len(workspace.layout.groups()) == 2
    assert_pages(workspace.layout, 4)
    workspace.mouse_down(workspace.tabs(group)[0][1].center)
    workspace.mouse_move((900, 500))
    workspace.cancel_drag()
    assert not workspace.dragging and workspace.pressed_tab is None
    assert_pages(workspace.layout, 4)


def test_window_dispatches_mouse_resize_and_focus_events(canvas, monkeypatch):
    from src.ui.app import run_window

    app = App(make_system(EXIT, cores=2))
    group = app.workspace.layout.groups()[0]
    position = app.workspace.tabs(group)[1][1].center
    frames = iter(
        [
            [pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=position)],
            [pygame.event.Event(pygame.MOUSEMOTION, pos=(700, 300))],
            [pygame.event.Event(pygame.WINDOWFOCUSLOST)],
            [pygame.event.Event(pygame.VIDEORESIZE, size=(800, 600))],
            [pygame.event.Event(pygame.QUIT)],
        ]
    )

    def events():
        batch = next(frames)
        for event in batch:
            if event.type == pygame.VIDEORESIZE:
                # Synthetic events do not resize SDL's surface like real WM events.
                pygame.display.set_mode(event.size, pygame.RESIZABLE)
        return batch

    monkeypatch.setattr(pygame.event, "get", events)
    run_window(app, "Dock events")
    assert app.selected == 1
    assert not app.workspace.dragging
    assert app.workspace.layout.header.w == 788
    assert app.system.cycle == 0


@pytest.mark.parametrize("target", ["tab", "bar", "hart", "cache", "BUS", "DMEM"])
def test_tab_selects_page_and_content_selects_cell(canvas, target):
    from tests.test_ui_bus import coherent_system

    surface, fonts = canvas
    app = App(coherent_system(EXIT))
    app.draw(surface, fonts)
    hart_group, devices = app.workspace.layout.groups()
    hart, cache, _ = app.workspace.cells(hart_group)
    if target in ("BUS", "DMEM"):
        app.workspace.select(target)
        position = devices.content.center
        focused = devices
        expected = devices.content
    else:
        position = {
            "tab": app.workspace.tabs(hart_group)[0][1].center,
            "bar": (hart_group.rect.right - 10, hart_group.rect.top + 10),
            "hart": hart.center,
            "cache": cache.center,
        }[target]
        focused = hart_group
        expected = hart if target == "hart" else cache if target == "cache" else hart_group.rect
    app.handle_click(position)
    app.workspace.mouse_up(position)
    app.draw(surface, fonts)
    assert app.workspace.layout.focused is focused
    assert app.workspace.focus_rect() == expected
    for group in app.workspace.layout.visible_groups():
        color = HIGHLIGHT if group.rect == expected else BORDER
        assert surface.get_at(group.rect.topleft)[:3] == color
    assert surface.get_at(expected.topleft)[:3] == HIGHLIGHT
    for rect in (hart, cache):
        color = HIGHLIGHT if rect == expected else BORDER
        assert surface.get_at((rect.centerx, rect.top))[:3] == color
    assert app.system.cycle == 0


def test_cell_focus_changes_to_page_on_tab_or_keyboard_selection(canvas):
    surface, fonts = canvas
    app = App(make_system(EXIT, cores=2))
    app.draw(surface, fonts)
    group = app.workspace.layout.groups()[0]
    hart, cache, _ = app.workspace.cells(group)
    for rect in (hart, cache):
        app.handle_click(rect.center)
        app.workspace.mouse_up(rect.center)
        assert app.workspace.focus_rect() == rect
    app.handle_click(app.workspace.tabs(group)[0][1].center)
    app.workspace.cancel_drag()
    assert app.workspace.focus_rect() == group.rect
    app.handle_click(cache.center)
    app.workspace.cancel_drag()
    app.select(1)
    assert app.workspace.focused_cell is None
    assert app.workspace.focus_rect() == group.rect


@pytest.mark.parametrize("count", [1, 2, 3, 4])
@pytest.mark.parametrize("size", [(1280, 720), (800, 600), (480, 320)])
def test_tab_borders_are_continuous_and_aligned(canvas, count, size):
    _, fonts = canvas
    surface = pygame.Surface(size)
    workspace = Workspace(count)
    workspace.layout.arrange(size)
    workspace.draw_tabs(surface, fonts)
    groups = workspace.layout.visible_groups()
    assert len({group.content.top for group in groups}) == 1
    for group in groups:
        bar = pygame.Rect(group.rect.x, group.rect.y, group.rect.w, TAB_HEIGHT)
        for y in (bar.top, bar.top + 1, bar.bottom - 2, bar.bottom - 1):
            assert all(surface.get_at((x, y))[:3] == BORDER for x in range(bar.left, bar.right))
