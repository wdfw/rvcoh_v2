"""Traditional platform file dialogs for the pygame Launcher."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryFile


class FileDialog:
    """Run Tk separately so its event loop cannot block pygame's event loop."""

    def __init__(self, initial, **options):
        self.output = TemporaryFile()
        request = json.dumps({"initial": str(initial), **options})
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-B", str(Path(__file__).resolve()), request],
                stdout=self.output,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
            )
        except OSError:
            self.output.close()
            raise

    def poll(self):
        """Return None while open, an empty string on cancel, or the chosen path."""
        if self.process.poll() is None:
            return None
        try:
            self.output.seek(0)
            text = self.output.read().decode("utf-8", errors="replace").strip()
            try:
                result = json.loads(text)
            except ValueError as error:
                raise RuntimeError(text or "File dialog exited without a result.") from error
            if not isinstance(result, dict):
                raise RuntimeError("Invalid file dialog result.")
            if self.process.returncode or result.get("error"):
                raise RuntimeError(result.get("error") or "File dialog failed.")
            if not isinstance(result.get("path"), str):
                raise RuntimeError("Invalid file dialog result.")
            return result["path"]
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


def choose_path(
    initial, *, directory=False, save=False, suffixes=(), title=None, parent_bounds=None
):
    """Show a modal Tk file dialog; return an empty string when cancelled."""
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError as error:
        raise RuntimeError(
            "File dialogs require Python Tk support. On Ubuntu / WSL, install python3-tk."
        ) from error

    path = Path(initial).expanduser() if initial else Path.cwd()
    folder = path if path.is_dir() else path.parent
    while not folder.is_dir() and folder != folder.parent:
        folder = folder.parent
    options = {"initialdir": str(folder.resolve())}
    if not directory and not path.is_dir():
        options["initialfile"] = path.name
    if not directory:
        patterns = suffixes or ((".yaml", ".yml") if save else ())
        options["filetypes"] = (
            [("Supported files", tuple(f"*{suffix}" for suffix in patterns))] if patterns else []
        ) + [("All files", "*")]

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        if parent_bounds is not None:
            x, y, width, height = parent_bounds
            # Tk centers its native chooser over a mapped parent. Use an invisible
            # one-pixel anchor at the pygame window's center, not the screen center.
            root.overrideredirect(True)
            root.attributes("-alpha", 0.0)
            root.geometry(f"1x1+{x + width // 2}+{y + height // 2}")
            root.deiconify()
            root.update_idletasks()
        options["parent"] = root
        options["title"] = title or (
            "Save Config" if save else "Choose folder" if directory else "Choose file"
        )
        if directory:
            selected = filedialog.askdirectory(**options, mustexist=False)
        elif save:
            selected = filedialog.asksaveasfilename(
                **options, defaultextension=".yaml", confirmoverwrite=True
            )
        else:
            selected = filedialog.askopenfilename(**options)
        return str(selected) if selected else ""
    except tk.TclError as error:
        raise RuntimeError(f"Could not open the file dialog: {error}") from error
    finally:
        if root is not None:
            root.destroy()


def main():
    try:
        request = json.loads(sys.argv[1])
        result = {"path": choose_path(**request)}
    except Exception as error:
        result = {"error": str(error)}
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
