"""Tab no longer selects a Hart; editor handling and number keys remain intact."""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import pygame

from src.ui.app import App, KEY_HELP


class HartShortcutTests(unittest.TestCase):
    def setUp(self):
        self.app = App.__new__(App)
        self.app.edit_menu = SimpleNamespace(handle=Mock(return_value=False))
        self.app.focused_goto = Mock(return_value=None)
        self.app.terminal_panel = SimpleNamespace(
            input=SimpleNamespace(handle_key=Mock(return_value=False))
        )
        self.app.speed_control = SimpleNamespace(handle_key=Mock(return_value=False))
        self.app.text_selection = SimpleNamespace(key=Mock(return_value=False))
        self.app._handle_mode_key = Mock(return_value=False)
        self.app._handle_storage_key = Mock()
        self.app.select = Mock()

    def test_tab_and_shift_tab_do_not_select_hart(self):
        for modifiers in (0, pygame.KMOD_SHIFT):
            self.assertTrue(self.app.handle_key(pygame.K_TAB, modifiers))
        self.app.select.assert_not_called()
        self.assertNotIn("[Tab]", KEY_HELP)

    def test_number_keys_still_select_hart(self):
        for hart, key in enumerate((pygame.K_1, pygame.K_2, pygame.K_3, pygame.K_4)):
            self.assertTrue(self.app.handle_key(key))
            self.app.select.assert_called_with(hart)

    def test_focused_editor_still_consumes_tab(self):
        editor = SimpleNamespace(handle_key=Mock(return_value=True))
        self.app.focused_goto.return_value = editor
        self.assertTrue(self.app.handle_key(pygame.K_TAB))
        editor.handle_key.assert_called_once_with(pygame.K_TAB, 0)
        self.app.select.assert_not_called()
        self.app._handle_storage_key.assert_not_called()


if __name__ == "__main__":
    unittest.main()
