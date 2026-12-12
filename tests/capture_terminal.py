"""Render actual multi-Hart stdout in the docked terminal page."""

import os
from pathlib import Path

import pygame

from src.ui.theme import Fonts
from tests.test_ui_terminal import output_app


def main():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    pygame.init()
    output = Path(__file__).resolve().parents[1] / "reference/ui_terminal_checks"
    output.mkdir(parents=True, exist_ok=True)
    fonts = Fonts()
    for count in range(1, 5):
        app = output_app(cores=count)
        for _ in range(3):
            app.step()
        app.workspace.select("Terminal")
        surface = pygame.Surface((1280, 720))
        app.draw(surface, fonts)
        path = output / f"terminal_{count}_harts.png"
        pygame.image.save(surface, path)
        print(path)
    pygame.quit()


if __name__ == "__main__":
    main()
