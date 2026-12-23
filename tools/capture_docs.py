"""Build examples in WSL, then capture the real pygame views without saving UI settings.

WSL:     python3 -B -m tools.capture_docs --build
Windows: python -B -m tools.capture_docs
"""

import argparse
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "output/docs-capture"

# Fixed capture sizes make these documentation overlays reproducible. Rectangles
# surround the relevant controls without covering their labels or values.
HIGHLIGHT_COLOR = (230, 61, 72)
README_IMAGES = {"launcher-compiler.png", "hello-code.png", "input-terminal.png"}
USAGE_HIGHLIGHTS = {
    "launcher-compiler.png": [
        (28, 96, 596, 67), (656, 96, 596, 134),
    ],
    "launcher-system.png": [(28, 329, 591, 145)],
    "launcher-cache.png": [(28, 563, 591, 68)],
    "launcher-bus.png": [(28, 329, 591, 145)],
    "launcher-dmem.png": [(28, 485, 591, 145)],
    "system-layout.png": [],
    "hello-terminal.png": [(1121, 110, 319, 28)],
    "hello-code.png": [
        (8, 651, 543, 43), (8, 799, 543, 75),
    ],
    "hello-assembly-dmem.png": [(565, 962, 128, 27)],
    "imem.png": [
        (1121, 544, 468, 25), (1121, 849, 468, 42),
    ],
    "input-terminal.png": [
        (1193, 882, 171, 76), (1121, 955, 468, 36),
    ],
}


def usage_image_name(name):
    return f"usage-{name}" if name in README_IMAGES else name


def draw_usage_highlights(surface, name):
    import pygame

    annotated = surface.copy()
    for bounds in USAGE_HIGHLIGHTS[name]:
        rect = pygame.Rect(bounds)
        if not annotated.get_rect().contains(rect.inflate(2, 2)):
            raise ValueError(f"Highlight outside {name}: {bounds}")
        pygame.draw.rect(annotated, (255, 255, 255), rect.inflate(2, 2), 1)
        pygame.draw.rect(annotated, HIGHLIGHT_COLOR, rect, 2)
    return annotated


def build():
    from src.config import load_config
    from src.ui.yaml_format import load_ui_yaml

    paths = load_ui_yaml(ROOT / "src/ui/config/last_settings.yaml")["paths"]
    for name in ("hello_world", "input", "matmul"):
        case = ROOT / "example" / name
        config = load_config(case / "config.yaml")
        subprocess.run(
            [sys.executable, "-B", str(ROOT / "src/compiler/compile.py"),
             str(case / "main.c"), str(BUILD / name), paths["cc"], paths["objdump"],
             paths["include"], paths["libc"],
             "--imem-base", hex(config.imem.base_address),
             "--dmem-base", hex(config.dmem.base_address)],
            cwd=ROOT, check=True,
        )


def capture(*, launcher_only=False):
    os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
    os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    import pygame
    from src.config import load_config
    from src.memory.loader import ELFLoader
    from src.system import System
    from src.ui.app import App
    from src.ui.launcher import Launcher
    from src.ui.launcher_view import LauncherView
    from src.ui.system_layout_view import SystemLayoutView
    from src.ui.theme import Fonts
    from src.ui.yaml_format import load_ui_yaml

    images = ROOT / "docs/images"
    images.mkdir(exist_ok=True)

    def save(name, surface):
        if name in README_IMAGES:
            pygame.image.save(surface, images / name)
        usage_name = usage_image_name(name)
        pygame.image.save(draw_usage_highlights(surface, name), images / usage_name)
        print(usage_name)

    Launcher.open_display((1280, 1040))
    try:
        with TemporaryDirectory(prefix="rvcoh-docs-") as temporary:
            launcher = Launcher(root=Path(temporary))
            launcher._show_settings(load_ui_yaml(ROOT / "src/ui/config/default_settings.yaml"))
            launcher.form.show(load_ui_yaml(ROOT / "example/hello_world/config.yaml"))
            launcher.loaded_config_path = launcher.variables["config"].get()
            launcher.write_log("Ready. Compile builds the program; Run opens the existing ELF.")
            view = launcher.view = LauncherView(launcher)
            for section in ("system", "cache", "bus", "dmem"):
                view.switch(tab="Config", section=section)
                surface = pygame.Surface((1280, 1040))
                view.draw(surface)
                save(f"launcher-{section}.png", surface)
                if section == "system":
                    save("launcher-compiler.png", surface)

        if launcher_only:
            return

        layout = SystemLayoutView(load_config(ROOT / "example/input/config.yaml"))
        surface = pygame.Surface((1280, 1320))
        layout.draw(surface)
        save("system-layout.png", surface)

        screen = pygame.display.set_mode((1600, 1000))
        fonts = Fonts()

        def new_app(name):
            case = ROOT / "example" / name
            return App(System(load_config(case / "config.yaml"),
                              ELFLoader(BUILD / name / "main.elf")), source_root=case)

        def step_until(app, condition):
            for _ in range(200000):
                app.step()
                if app.message:
                    raise RuntimeError(app.message)
                if condition():
                    return
            raise RuntimeError("Screenshot checkpoint not reached")

        def draw(app, name, panel):
            app.workspace.select(panel)
            app.draw(screen, fonts)
            save(name, screen)

        hello = new_app("hello_world")
        step_until(hello, lambda: hello.system.finished)
        assert hello.system.console.output_lines == [(0, b"Hello world")]
        draw(hello, "hello-terminal.png", "Terminal")

        matrix = new_app("matmul")

        def matrix_checkpoint():
            source = matrix.system.image.source_at(matrix.system.harts[0].pc)
            return (matrix.system.cycle > 500 and source is not None
                    and matrix.system.caches[0].status.value.upper() == "HIT"
                    and Path(source.path).name == "main.c" and source.line == 23)

        step_until(matrix, matrix_checkpoint)
        draw(matrix, "hello-code.png", "DMEM")
        matrix.source_panels[0].show_assembly = True
        draw(matrix, "hello-assembly-dmem.png", "DMEM")
        matrix.source_panels[0].show_assembly = False
        draw(matrix, "imem.png", "IMEM")

        app = new_app("input")
        console = app.system.console
        step_until(app, lambda: all(console.waiting_for_input.get(i)
                                   for i in range(app.system.config.system.num_cores)))
        editor = app.terminal_panel.input
        editor.sync(0)
        editor.text = "42"
        editor.submit()
        step_until(app, lambda: any(b"Enter your name:" in row.data
                                   for row in console.display_lines))
        step_until(app, lambda: console.waiting_for_input.get(0, False))
        editor.sync(0)
        editor.text = "Alice"
        editor.cursor = len(editor.text)
        editor.opened = True
        app.source_panels[0].show_assembly = True
        draw(app, "input-terminal.png", "Terminal")
    finally:
        pygame.quit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--launcher-only", action="store_true")
    args = parser.parse_args()
    build() if args.build else capture(launcher_only=args.launcher_only)
