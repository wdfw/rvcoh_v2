"""Pygame window loop and input routing for the simulation UI."""

import warnings

import pygame

from src.ui.arrow_repeat import ARROW_KEYS
from src.ui.theme import FRAMES_PER_SECOND, WINDOW_SIZE, Fonts


def set_minimum_window_size(size):
    """Set native resize constraints once, without resizing/repositioning on events."""
    # This bridge is needed while the UI uses pygame.display's Surface API.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", category=DeprecationWarning, message="Please use Window")
        pygame.Window.from_display_module().minimum_size = size


def run_window(app, title):
    pygame.display.init()
    pygame.font.init()
    try:
        pygame.display.set_mode(WINDOW_SIZE, pygame.RESIZABLE)
        set_minimum_window_size((1, 1))
        pygame.display.set_caption(title)
        pygame.key.stop_text_input()
        pygame.key.set_repeat()  # Only arrows repeat; Enter/reset/Space retain their own behavior.
        fonts = Fonts()
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                if not handle_event(app, event):
                    return "close" if event.type in (pygame.QUIT, pygame.WINDOWCLOSE) else None
            app.update()
            # SDL updates the display Surface on resize. Reapplying event.size
            # here can feed old dimensions back to the window manager mid-drag.
            surface = pygame.display.get_surface()
            app.draw(surface, fonts)
            pygame.display.flip()
            clock.tick(FRAMES_PER_SECOND)
    finally:
        pygame.quit()


def handle_event(app, event):
    if event.type in (pygame.QUIT, pygame.WINDOWCLOSE):
        return False
    if event.type == pygame.KEYUP:
        app.arrow_repeat.release(event.key)
    elif event.type == pygame.KEYDOWN:
        if event.key in ARROW_KEYS:
            if not app.arrow_repeat.press(event.key, pygame.time.get_ticks()):
                return True
        elif event.key not in (
            pygame.K_LSHIFT,
            pygame.K_RSHIFT,
            pygame.K_LCTRL,
            pygame.K_RCTRL,
            pygame.K_LALT,
            pygame.K_RALT,
        ):
            app.arrow_repeat.clear()
    elif event.type in (pygame.WINDOWFOCUSLOST, pygame.MOUSEBUTTONDOWN):
        app.arrow_repeat.clear()
    if app.edit_menu.handle(event):
        return True
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
        app.open_edit_menu(event.pos)
        return True
    if event.type == pygame.KEYDOWN:
        return app.handle_key(event.key, event.dict.get("mod", 0))
    if event.type == pygame.TEXTINPUT:
        app.input_text(event.text)
    if event.type == pygame.KEYUP and event.key == pygame.K_SPACE:
        app.release_space()
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        app.handle_click(event.pos)
    if event.type == pygame.MOUSEMOTION:
        app.mouse_move(event.pos)
    if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
        app.mouse_up(event.pos)
    if event.type == pygame.MOUSEWHEEL:
        app.scroll(pygame.mouse.get_pos(), event.y)
    if event.type == pygame.WINDOWFOCUSLOST:
        app.release_space()
        app.mode_selector.opened = False
        app.workspace.cancel_drag()
        app.speed_control.cancel_edit()
        app.terminal_panel.input.blur()
        app.blur_goto()
        app.text_selection.dragging = False
        for control in [*app.goto_controls(), app.terminal_panel.input, app.speed_control]:
            control.entry.dragging = False
    return True
