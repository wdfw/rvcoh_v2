"""Route vertical scrolling to the focused storage or output panel."""

import pygame


def home_focused(app):
    """Restore tracking only for the selected cache, or home the selected DMEM."""
    page = app.workspace.layout.focused.active
    if page == "DMEM":
        app.memory_panel.home()
    elif isinstance(page, int) and app.cache_panels:
        if app.workspace.focused_cell != "hart":
            app.cache_panels[page].home()


def handle_code_key(app, key, modifiers=0):
    group = app.workspace.layout.focused
    if not isinstance(group.active, int) or app.workspace.focused_cell != "code":
        return False
    panel = app.source_panels[group.active]
    if modifiers & pygame.KMOD_SHIFT and key == pygame.K_c:
        panel.show_assembly = not panel.show_assembly
        panel.home()
    elif key == pygame.K_HOME:
        panel.home()
    return True


def scroll_focused(app, delta, by_page=False):
    """Move the focused panel by one row or its visible page capacity."""
    group = app.workspace.layout.focused
    page = group.active
    if page == "BUS":
        app.bus_panel.scroll(delta, by_page=by_page)
    elif page == "DMEM":
        app.memory_panel.resize(group.content)
        if by_page:
            app.memory_panel.change_page(delta)
        else:
            app.memory_panel.scroll(delta)
    elif page == "Terminal":
        app.terminal_panel.scroll(-delta, by_page=by_page)
    elif isinstance(page, int):
        if app.workspace.focused_cell == "code":
            panel = app.source_panels[page]
            panel.scroll(delta, by_page=by_page)
            return
        if app.workspace.focused_cell == "hart" or not app.cache_panels:
            return
        panel = app.cache_panels[page]
        rect = app.workspace.cells(group)[1]
        rows = panel.visible_rows(rect)
        panel.scroll(delta, rows, step=1, by_page=by_page)
