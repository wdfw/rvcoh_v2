"""Pygame launcher, using the local compiler and config."""

import shutil
import sys
import threading
from pathlib import Path
from queue import Empty, Queue

import pygame
import yaml

from src.config import Config
from src.memory.loader import ELFLoader
from src.system import System
from src.ui.app import App, run_window
from src.ui.config_form import ConfigForm, config_to_mapping, save_yaml
from src.ui.launcher_dialog import FileDialog
from src.ui.launcher_widgets import Value
from src.ui.toolchain import CompileResult, build_program, source_root
from src.ui.yaml_format import dump_yaml, load_ui_yaml

ROOT = Path(__file__).resolve().parents[2]
PATH_FIELDS = (
    ("python", "Python executable", False),
    ("cc", "RISC-V GCC", False),
    ("objdump", "RISC-V objdump", False),
    ("include", "C headers", True),
    ("libc", "RV32IM / ILP32 libc.a", False),
    ("linker", "Linker script", False),
    ("startup", "Startup assembly", False),
    ("copyright", "Copyright file", False),
)


def default_paths(root: Path) -> dict:
    """Use this computer's toolchain; let the compiler generate runtime files."""
    picolibc = root / ".toolchains/picolibc/usr"
    library = picolibc / "lib/picolibc/riscv64-unknown-elf"
    defaults = {
        "python": sys.executable,
        "cc": shutil.which("riscv64-unknown-elf-gcc") or "",
        "objdump": shutil.which("riscv64-unknown-elf-objdump") or "",
    }
    for key, path in (
        ("include", library / "include"),
        ("libc", library / "lib/rv32im/ilp32/libc.a"),
        ("copyright", picolibc / "share/doc/picolibc-riscv64-unknown-elf/copyright"),
    ):
        defaults[key] = str(path) if path.exists() else ""
    return defaults


class Launcher:
    def __init__(self, root: Path = ROOT):
        self.root = root
        config_folder = root / "src/ui/config"
        self.default_settings_path = config_folder / "default_settings.yaml"
        self.settings_path = config_folder / "last_settings.yaml"
        self.busy = False
        self.results = Queue()
        self.variables = {
            key: Value()
            for key in ("program", "config", "output", *(row[0] for row in PATH_FIELDS))
        }
        self.loaded_config_path = ""
        self.status = Value("READY")
        self.log = Value()
        self.form = ConfigForm()
        self.dialog = None
        self.message = None
        self.closed = False
        self.view = None
        self._restore()

    def compile(self):
        if self.busy:
            return
        if not self.apply_config_path():
            self._compile_error(self.log.get().strip())
            return
        try:
            config = self.form.read()
            values = {key: variable.get().strip() for key, variable in self.variables.items()}
            if not values["program"] or not values["output"]:
                raise ValueError("select a program and an output folder")
        except (ValueError, TypeError) as error:
            self._compile_error(f"error: {error}")
            return
        if not self._remember(config, values):
            self._compile_error(self.log.get().strip())
            return
        self.busy = True
        self.status.set("COMPILING")
        self.write_log("Compiling...\n")
        worker = threading.Thread(target=self._build, args=(config, values), daemon=True)
        worker.start()

    def run(self):
        """Open an existing ELF without invoking the compiler."""
        if self.busy or not self.apply_config_path():
            return
        try:
            config = self.form.read()
            values = {key: variable.get().strip() for key, variable in self.variables.items()}
            program = Path(values["program"]).resolve()
            if not program.is_file() or program.suffix.lower() not in (".c", ".elf"):
                raise ValueError("choose an existing .c or .elf file")
            elf = program
            if program.suffix.lower() == ".c":
                if not values["output"]:
                    raise ValueError("select the compiled output folder")
                elf = Path(values["output"]).resolve() / f"{program.stem}.elf"
            if not elf.is_file():
                raise ValueError(f"ELF not found: {elf}; use Compile first")
            root = program.parent
            if program.suffix.lower() == ".elf":
                root = source_root(elf, ELFLoader(elf).parse())
            if not self._remember(config, values):
                return
            result = CompileResult(True, elf, root, f"Using ELF: {elf}\n")
            self.write_log(result.log)
            self._run(result, config)
        except (OSError, ValueError, TypeError) as error:
            self.write_log(f"error: {error}")

    def apply_config_path(self, _event=None):
        path = self.variables["config"].get().strip()
        if path and path != self.loaded_config_path:
            return self.read_config(path)
        return True

    def reset_config(self):
        try:
            settings = load_ui_yaml(self.default_settings_path)
            self.form.show(settings["config"])
            values = {key: variable.get() for key, variable in self.variables.items()}
            # Defaults overrides the form, not the selected paths. Do not reload
            # the unchanged YAML path on the next Compile / Run / close action.
            self.loaded_config_path = values["config"].strip()
            saved = load_ui_yaml(self.settings_path) if self.settings_path.exists() else {}
            saved.setdefault("paths", {}).update(values)
            saved["config"] = settings["config"]
            self.settings_path.write_text(dump_yaml(saved), encoding="utf-8")
            self.write_log(f"Restored config from {self.default_settings_path}; paths unchanged")
        except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as error:
            self.write_log(f"error: {error}")

    def read_config(self, path):
        try:
            self.form.show(load_ui_yaml(path))
            self.loaded_config_path = str(path)
            self.variables["config"].set(str(path))
            self.write_log(f"Loaded {path}")
            return True
        except (OSError, ValueError, TypeError, yaml.YAMLError) as error:
            self.write_log(f"error: {error}")
            return False

    def load_yaml(self):
        self.dialog = FileDialog(
            self.variables["config"].get(), self.read_config, suffixes=(".yaml", ".yml")
        )

    def save_yaml(self):
        try:
            self.form.read()
            self.dialog = FileDialog(
                self.variables["config"].get() or str(self.root / "config.yaml"),
                self.save_config,
                save=True,
            )
        except (OSError, ValueError, TypeError) as error:
            self.write_log(f"error: {error}")

    def save_config(self, path):
        save_yaml(self.form.read(), Path(path), source=self.form.field_literals())
        self.loaded_config_path = str(path)
        self.variables["config"].set(path)
        self.write_log(f"Saved {path}")

    def write_log(self, text):
        self.log.set(text)
        if self.view:
            self.view.log_scroll = 0

    def close(self):
        if self.busy:
            self.write_log("Compilation is running; close after it finishes.")
            return
        if not self.apply_config_path():
            return
        try:
            config = self.form.read()
            values = {key: variable.get().strip() for key, variable in self.variables.items()}
            if self._remember(config, values):
                self.closed = True
        except (ValueError, TypeError) as error:
            self.write_log(f"error: {error}")

    def _browse(self, key, directory):
        if key == "config":
            self.load_yaml()
            return
        self.dialog = FileDialog(
            self.variables[key].get() or str(self.root),
            self.variables[key].set,
            directory=directory,
            suffixes=(".c", ".elf") if key == "program" else (),
        )

    def _build(self, config, values):
        try:
            result = build_program(values["program"], values["output"], config, values)
        except Exception as error:
            result = CompileResult(
                False,
                None,
                Path(values["program"]).parent,
                f"error: {type(error).__name__}: {error}",
            )
        self.results.put(result)

    def _poll(self):
        try:
            result = self.results.get_nowait()
        except Empty:
            return
        self.busy = False
        if result.ok:
            self.status.set("BUILD READY")
            self.write_log(result.log)
        else:
            self._compile_error(result.log)

    def _compile_error(self, log):
        """Present the error on the UI thread; keep full diagnostics in the log."""
        self.write_log(log)
        self.status.set("BUILD FAILED")
        lines = log.strip().splitlines()
        errors = [line for line in lines if "error" in line.lower()]
        summary = "\n".join((errors or lines)[-6:])[-1200:]
        self.message = ("Compile failed", summary or "Compilation failed.")

    def _run(self, result, config):
        size = pygame.display.get_surface().get_size() if pygame.display.get_surface() else None
        try:
            app = App(System(config, ELFLoader(result.elf)), source_root=result.source_root)
            pygame.key.set_repeat()
            run_window(app, f"RVCOH v2 - {result.elf.name}")
        except (OSError, ValueError, TypeError) as error:
            self.write_log(result.log + f"error: {error}")
        finally:
            if size:
                self.open_display(size)
                # The simulator closes pygame, so recreate its invalidated font objects.
                if self.view:
                    self.view.reset_fonts()

    @staticmethod
    def open_display(size=(1120, 860)):
        pygame.display.init()
        pygame.font.init()
        pygame.display.set_mode(size, pygame.RESIZABLE)
        pygame.display.set_caption("RVCOH v2 - Launcher")
        pygame.key.set_repeat(400, 35)
        pygame.key.start_text_input()

    def _restore(self):
        try:
            self._initialize_settings()
            settings = load_ui_yaml(self.settings_path)
            self._show_settings(settings)
        except (OSError, ValueError, TypeError, KeyError, yaml.YAMLError) as error:
            self.write_log(f"error: {error}")

    def _initialize_settings(self):
        self.default_settings_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.default_settings_path.exists():
            paths = dict.fromkeys(self.variables, "") | default_paths(self.root)
            settings = {"paths": paths, "config": config_to_mapping(Config())}
            self.default_settings_path.write_text(dump_yaml(settings), encoding="utf-8")
        if not self.settings_path.exists():
            self.settings_path.write_text(
                self.default_settings_path.read_text(encoding="utf-8"), encoding="utf-8"
            )

    def _show_settings(self, settings):
        paths = settings["paths"]
        self.form.show(settings["config"])
        for key, variable in self.variables.items():
            variable.set(paths.get(key, ""))
        self.loaded_config_path = self.variables["config"].get().strip()

    def _remember(self, config, values):
        try:
            self.settings_path.parent.mkdir(parents=True, exist_ok=True)
            self.settings_path.write_text(
                dump_yaml(
                    {
                        "paths": values,
                        "config": config_to_mapping(config, source=self.form.field_literals()),
                    },
                ),
                encoding="utf-8",
            )
            return True
        except OSError as error:
            self.write_log(f"error saving settings: {error}")
            return False


def main():
    from src.ui.launcher_view import LauncherView

    Launcher.open_display()
    app = Launcher()
    app.view = LauncherView(app)
    clock = pygame.time.Clock()
    try:
        while not app.closed:
            app.view.draw(pygame.display.get_surface())
            pygame.display.flip()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    app.close()
                elif event.type == pygame.VIDEORESIZE:
                    Launcher.open_display((max(820, event.w), max(620, event.h)))
                else:
                    app.view.handle(event)
            app._poll()
            clock.tick(30)
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
