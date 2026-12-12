"""Pygame window loop and input routing for the simulation UI."""

import pygame

from src.ui.theme import FRAMES_PER_SECOND, WINDOW_SIZE, Fonts


def run_window(app, title):
    pygame.display.init()
    pygame.font.init()
    try:
        surface = pygame.display.set_mode(WINDOW_SIZE, pygame.RESIZABLE)
        pygame.display.set_caption(title)
        pygame.key.stop_text_input()
        fonts = Fonts()
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                if not handle_event(app, event):
                    return
                if event.type == pygame.VIDEORESIZE:
                    surface = pygame.display.set_mode(event.size, pygame.RESIZABLE)
                    app.workspace.layout.arrange(event.size)
            app.update()
            app.draw(surface, fonts)
            pygame.display.flip()
            clock.tick(FRAMES_PER_SECOND)
    finally:
        pygame.quit()


def handle_event(app, event):
    if event.type == pygame.QUIT:
        return False
    if event.type == pygame.KEYDOWN:
        return app.handle_key(event.key, event.dict.get("mod", 0))
    if event.type == pygame.TEXTINPUT:
        app.speed_control.input_text(event.text)
    if event.type == pygame.KEYUP and event.key == pygame.K_SPACE:
        app.release_space()
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
        app.handle_click(event.pos)
    if event.type == pygame.MOUSEMOTION:
        app.workspace.mouse_move(event.pos)
    if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
        app.workspace.mouse_up(event.pos)
    if event.type == pygame.MOUSEWHEEL:
        app.scroll(pygame.mouse.get_pos(), event.y)
    if event.type == pygame.WINDOWFOCUSLOST:
        app.release_space()
        app.mode_selector.opened = False
        app.workspace.cancel_drag()
        app.speed_control.cancel_edit()
    return True
