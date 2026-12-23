"""Real compiler / pygame smoke check. Run in the toolchain OS.

python -B -m tests.smoke_launcher
All generated files and UI settings are isolated in a temporary folder.
"""

import os
from pathlib import Path
from tempfile import TemporaryDirectory

import pygame

from src.ui import launcher
from src.ui.launcher_view import LauncherView


def main():
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    root = Path(__file__).resolve().parents[1]
    launcher.Launcher.open_display()
    original_run = launcher.run_window
    observed = []

    def simulate(app, title):
        for _ in range(100000):
            app.step()
            assert not app.message, app.message
            if app.system.finished:
                break
        assert app.system.finished
        assert app.system.console.output_lines == [(0, b"Hello world")]
        observed.append(app.system.cycle)
        # Exercise the real window loop and pygame.quit, then return to Launcher.
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        original_run(app, title)

    try:
        with TemporaryDirectory(prefix="rvcoh-pygame-smoke-") as temporary:
            app = launcher.Launcher(root=Path(temporary))
            app.view = LauncherView(app)
            paths = launcher.default_paths(root)
            paths.update(
                program=str(root / "example/hello_world/main.c"),
                output=str(Path(temporary) / "build"),
            )
            for key, value in paths.items():
                app.variables[key].set(value)
            assert app.read_config(root / "example/hello_world/config.yaml")
            app.compile()
            assert app.busy, app.log.get()
            result = app.results.get(timeout=60)
            app.results.put(result)
            app._poll()
            assert result.ok, result.log
            assert not (Path(temporary) / "build/config.yaml").exists()
            launcher.run_window = simulate
            app.run()
            assert observed, app.log.get()
            app.view.draw(pygame.display.get_surface())
            print(f"Compile -> Run -> Hello world -> Launcher OK ({observed[0]} cycles)")
    finally:
        launcher.run_window = original_run
        pygame.quit()


if __name__ == "__main__":
    main()
