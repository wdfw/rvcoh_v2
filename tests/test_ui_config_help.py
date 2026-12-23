"""Config help contains examples and stays readable at supported window sizes."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.ui.config_form import ConfigForm, SECTIONS, field_info
from src.ui.launcher import Launcher
from src.ui.launcher_view import LauncherView
from src.ui.launcher_widgets import wrapped_lines


class ConfigHelpTests(unittest.TestCase):
    def test_every_visible_setting_has_an_example(self):
        form = ConfigForm()
        for section, key in form.variables:
            with self.subTest(section=section, key=key):
                if section == "instruction":
                    self.assertIn("e.g.", SECTIONS[section][2])
                else:
                    label, hint = field_info(section, key)
                    self.assertTrue(label)
                    self.assertIn("e.g.", hint)
        self.assertIn("0x00000000", field_info("imem", "base_address")[1])
        self.assertIn("0x80000000", field_info("dmem", "base_address")[1])
        self.assertIn("64KiB", field_info("dmem", "size")[1])
        self.assertIn("Integer >= 0", field_info("system", "seed")[1])

    def test_wrapped_help_does_not_overlap_next_field(self):
        Launcher.open_display((1280, 1040))
        try:
            with TemporaryDirectory() as directory:
                app = Launcher(root=Path(directory))
                view = LauncherView(app)
                for size in ((820, 620), (1280, 1040)):
                    for section in SECTIONS:
                        if section == "instruction":
                            continue
                        with self.subTest(size=size, section=section):
                            view.switch(section=section)
                            view.draw(pygame.Surface(size))
                            fields = [
                                (key, variable) for (group, key), variable in app.form.variables.items()
                                if group == section
                            ]
                            for (key, variable), (_, next_variable) in zip(fields, fields[1:]):
                                lines = wrapped_lines(
                                    field_info(section, key)[1], view.ui.small, view.content.w - 36
                                )
                                bottom = view.ui.entries[variable].rect.top + 38 + len(lines) * 18
                                self.assertLessEqual(bottom, view.ui.entries[next_variable].rect.top)
        finally:
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
