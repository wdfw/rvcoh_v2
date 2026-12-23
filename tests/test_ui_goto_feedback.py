"""Go errors temporarily replace the preceding hint row without resizing controls."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.ui.goto_control import GOTO_HEIGHT, GoToControl
from src.ui.theme import ERROR_TEXT, LINE_HEIGHT, PANEL, Fonts, draw_text


class GoFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pygame.init()
        pygame.display.set_mode((1000, 200))
        cls.fonts = Fonts()

    @classmethod
    def tearDownClass(cls):
        pygame.quit()

    def test_error_replaces_hint_without_resizing(self):
        for mode in ("Set", "Address"):
            for width in (220, 420, 900):
                with self.subTest(mode=mode, width=width):
                    surface = pygame.Surface((1000, 200))
                    rect = pygame.Rect(10, 80, width, GOTO_HEIGHT)
                    hint = pygame.Rect(rect.x, rect.y - LINE_HEIGHT, width, LINE_HEIGHT)
                    control = GoToControl(lambda *_: None, mode=mode)
                    control.draw(surface, self.fonts, rect)
                    field, button = control.field.copy(), control.button.copy()
                    surface.fill("magenta", hint)
                    control.value.set("xyz")
                    control.submit()
                    with patch("src.ui.goto_control.draw_text", wraps=draw_text) as text:
                        control.draw(surface, self.fonts, rect)
                    error = text.call_args_list[-1].args
                    self.assertEqual(error[2:6], (control.error, hint.topleft, ERROR_TEXT, width))
                    self.assertEqual(control.field, field)
                    self.assertEqual(control.button, button)
                    self.assertEqual(button.right, rect.right)
                    self.assertEqual(surface.get_at((hint.right - 1, hint.bottom - 1))[:3], PANEL)
                    control.editing = True
                    control.entry.anchor, control.entry.cursor = 0, 3
                    control.input_text("0")
                    self.assertFalse(control.error)
                    surface.fill("magenta", hint)
                    control.draw(surface, self.fonts, rect)
                    self.assertEqual(surface.get_at(hint.topleft)[:3], (255, 0, 255))
                    self.assertEqual(control.field, field)

    def test_error_does_not_paint_outside_panel_clip(self):
        surface = pygame.Surface((500, 200))
        surface.fill("magenta")
        rect = pygame.Rect(10, 80, 420, GOTO_HEIGHT)
        surface.set_clip(rect)
        control = GoToControl(lambda *_: None, mode="Set")
        control.error = "Set must be 0..31"
        control.draw(surface, self.fonts, rect)
        self.assertEqual(surface.get_at((rect.x, rect.y - 1))[:3], (255, 0, 255))
        self.assertEqual(surface.get_clip(), rect)


if __name__ == "__main__":
    unittest.main()
