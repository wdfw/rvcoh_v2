"""Independent pygame preview process; the Launcher remains responsive."""

import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile

from src.config import Config
from src.ui.config_form import config_to_mapping


class LayoutWindow:
    def __init__(self, config, *, parent_bounds=None):
        self.output = TemporaryFile()
        try:
            with TemporaryFile() as request:
                request.write(
                    json.dumps(
                        {
                            "config": config_to_mapping(config),
                            "parent_bounds": parent_bounds,
                        }
                    ).encode("utf-8")
                )
                request.seek(0)
                self.process = subprocess.Popen(
                    [sys.executable, "-B", "-m", "src.ui.system_layout_window"],
                    cwd=Path(__file__).resolve().parents[2],
                    stdin=request,
                    stdout=self.output,
                    stderr=subprocess.STDOUT,
                    env={
                        **os.environ,
                        "PYGAME_HIDE_SUPPORT_PROMPT": "1",
                        "PYTHONIOENCODING": "utf-8",
                    },
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
        except Exception:
            self.output.close()
            raise

    def poll(self):
        """Return False while open, True on close, or raise with child diagnostics."""
        if self.process.poll() is None:
            return False
        try:
            if self.process.returncode:
                self.output.seek(0)
                raise RuntimeError(
                    self.output.read().decode("utf-8", errors="replace").strip()
                    or "System layout window failed."
                )
            return True
        finally:
            self.output.close()

    def cancel(self):
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.output.close()


def run_preview(config, parent_bounds=None):
    import pygame

    from src.ui.system_layout_view import SystemLayoutView
    from src.ui.window import set_minimum_window_size

    pygame.display.init()
    pygame.font.init()
    desktop_width, desktop_height = pygame.display.get_desktop_sizes()[0]
    size = (min(1200, max(820, desktop_width - 60)), min(900, max(600, desktop_height - 80)))
    if parent_bounds:
        x, y, width, height = parent_bounds
        os.environ["SDL_VIDEO_WINDOW_POS"] = (
            f"{max(0, x + (width - size[0]) // 2)},{max(0, y + (height - size[1]) // 2)}"
        )
    try:
        pygame.display.set_mode(size, pygame.RESIZABLE)
        pygame.display.set_caption("RVCOH v2 - System layout")
        set_minimum_window_size((820, 600))
        view = SystemLayoutView(config)
        clock = pygame.time.Clock()
        while True:
            for event in pygame.event.get():
                if not view.handle(event, pygame.display.get_surface().get_height()):
                    return
            view.draw(pygame.display.get_surface())
            pygame.display.flip()
            clock.tick(30)
    finally:
        pygame.quit()


def main():
    request = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    run_preview(Config.from_mapping(request["config"]), request.get("parent_bounds"))


if __name__ == "__main__":
    main()
