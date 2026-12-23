"""Idle uses bright cyan rather than the memory-access stage color."""

import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import pygame

from src.core.hart_stage import HartStage
from src.ui import hart_panel
from src.ui.hart_status import status_color
from src.ui.theme import DIM_TEXT, HART_IDLE, HART_RUNNING, HART_STAGE_COLORS, Fonts


class StageColorTests(unittest.TestCase):
    def test_idle_is_distinct_from_execution_stages(self):
        self.assertEqual(status_color("IDLE"), HART_IDLE)
        self.assertEqual(HART_IDLE, (100, 225, 235))
        self.assertNotIn(HART_IDLE, HART_STAGE_COLORS.values())
        self.assertEqual(status_color("MEMORY_ACCESS"), (120, 200, 120))
        self.assertEqual(status_color("HIT"), HART_RUNNING)
        self.assertEqual(len(set(HART_STAGE_COLORS.values())), len(HART_STAGE_COLORS))

    def test_heading_summary_and_flow_use_status_palette(self):
        pygame.init()
        try:
            surface = pygame.display.set_mode((1000, 450))
            fonts = Fonts()
            for stage in (HartStage.IDLE, HartStage.MEMORY_ACCESS):
                with self.subTest(stage=stage):
                    hart = SimpleNamespace(
                        hart_id=0, stage=stage, exited=False, pc=0,
                        imem=SimpleNamespace(peek=lambda *_: 0x13),
                        read_reg=lambda _: 0,
                    )
                    with patch("src.ui.hart_panel.draw_text", wraps=hart_panel.draw_text) as draw:
                        hart_panel.draw_hart(
                            surface, fonts, pygame.Rect(0, 0, 1000, 400),
                            hart, [0] * 32, None, 0,
                        )
                        calls = [(call.args[2], call.args[4]) for call in draw.call_args_list
                                 if len(call.args) > 4]
                        color = status_color(stage.value.upper())
                        self.assertIn((stage.value.upper(), color), calls)
                        self.assertIn(("MEM", color if stage is HartStage.MEMORY_ACCESS else DIM_TEXT), calls)
                        draw.reset_mock()
                        hart_panel.draw_summary(
                            surface, fonts, pygame.Rect(0, 400, 1000, 50), hart,
                            SimpleNamespace(source_at=lambda _: None),
                        )
                        self.assertEqual(draw.call_args_list[1].args[4], color)
        finally:
            pygame.quit()


if __name__ == "__main__":
    unittest.main()
