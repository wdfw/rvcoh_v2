"""Native dialog options and cleanup without opening interactive test windows."""

import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.ui import launcher_dialog
from src.ui.launcher_dialog import FileDialog, choose_path


class DialogError(Exception):
    pass


@pytest.fixture
def native(monkeypatch):
    root = Mock()
    backend = SimpleNamespace(
        askopenfilename=Mock(return_value=""),
        asksaveasfilename=Mock(return_value=""),
        askdirectory=Mock(return_value=""),
    )
    toolkit = SimpleNamespace(Tk=Mock(return_value=root), TclError=DialogError, filedialog=backend)
    monkeypatch.setitem(sys.modules, "tkinter", toolkit)
    return root, backend, toolkit


def test_open_options_preserve_unicode_filename_and_filters(native, tmp_path):
    root, backend, _ = native
    path = tmp_path / "中文 folder" / "hello world.c"
    path.parent.mkdir()
    path.write_text("int main(void) { return 0; }")
    backend.askopenfilename.return_value = str(path)
    assert choose_path(str(path), suffixes=(".c", ".elf")) == str(path)
    options = backend.askopenfilename.call_args.kwargs
    assert options["parent"] is root
    assert options["initialdir"] == str(path.parent)
    assert options["initialfile"] == path.name
    assert options["filetypes"] == [("Supported files", ("*.c", "*.elf")), ("All files", "*")]
    root.withdraw.assert_called_once()
    root.attributes.assert_called_once_with("-topmost", True)
    root.destroy.assert_called_once()


def test_save_uses_config_extension_and_native_overwrite_confirmation(native, tmp_path):
    root, backend, _ = native
    path = tmp_path / "config.yaml"
    path.write_text("existing config")
    backend.asksaveasfilename.return_value = str(path)
    assert choose_path(str(path), save=True) == str(path)
    options = backend.asksaveasfilename.call_args.kwargs
    assert options["title"] == "Save Config"
    assert options["defaultextension"] == ".yaml"
    assert options["confirmoverwrite"] is True
    assert options["filetypes"][0][1] == ("*.yaml", "*.yml")
    assert path.read_text() == "existing config"
    root.destroy.assert_called_once()


def test_folder_uses_existing_parent_without_file_filters(native, tmp_path):
    root, backend, _ = native
    target = tmp_path / "new output"
    backend.askdirectory.return_value = str(target)
    assert choose_path(str(target), directory=True) == str(target)
    options = backend.askdirectory.call_args.kwargs
    assert options["initialdir"] == str(tmp_path)
    assert options["mustexist"] is False
    assert "filetypes" not in options and "initialfile" not in options
    assert not target.exists()
    root.destroy.assert_called_once()


def test_missing_initial_path_uses_nearest_existing_folder(native, tmp_path):
    _, backend, _ = native
    choose_path(str(tmp_path / "missing" / "nested" / "config.yaml"), title="Load Config")
    options = backend.askopenfilename.call_args.kwargs
    assert options["initialdir"] == str(tmp_path)
    assert options["initialfile"] == "config.yaml"
    assert options["title"] == "Load Config"


@pytest.mark.parametrize("cancelled", ["", None, ()])
def test_cancel_returns_empty_selection_and_destroys_root(native, tmp_path, cancelled):
    root, backend, _ = native
    backend.askopenfilename.return_value = cancelled
    assert choose_path(str(tmp_path)) == ""
    root.destroy.assert_called_once()


def test_dialog_failure_destroys_hidden_root(native, tmp_path):
    root, backend, _ = native
    backend.askopenfilename.side_effect = DialogError("display error")
    with pytest.raises(RuntimeError, match="display error"):
        choose_path(str(tmp_path))
    root.destroy.assert_called_once()


def test_root_creation_failure_is_reported(native, tmp_path):
    root, _, toolkit = native
    toolkit.Tk.side_effect = DialogError("no display")
    with pytest.raises(RuntimeError, match="no display"):
        choose_path(str(tmp_path))
    root.destroy.assert_not_called()


@pytest.mark.parametrize("mode", ["open", "save", "directory"])
@pytest.mark.parametrize("bounds", [(80, 120, 1120, 860), (-1200, 50, 820, 620)])
def test_dialog_uses_launcher_center_as_mapped_invisible_parent(native, tmp_path, mode, bounds):
    root, backend, _ = native
    x, y, width, height = bounds

    def opened(**options):
        assert options["parent"] is root
        root.geometry.assert_called_once_with(f"1x1+{x + width // 2}+{y + height // 2}")
        root.overrideredirect.assert_called_once_with(True)
        root.attributes.assert_any_call("-alpha", 0.0)
        root.deiconify.assert_called_once()
        root.update_idletasks.assert_called_once()
        return ""

    getattr(
        backend,
        {"open": "askopenfilename", "save": "asksaveasfilename", "directory": "askdirectory"}[mode],
    ).side_effect = opened
    assert (
        choose_path(
            str(tmp_path), save=mode == "save", directory=mode == "directory", parent_bounds=bounds
        )
        == ""
    )
    root.destroy.assert_called_once()


def test_missing_tk_reports_dependency(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "tkinter", None)
    with pytest.raises(RuntimeError, match="python3-tk"):
        choose_path(str(tmp_path))


@pytest.fixture
def child(monkeypatch):
    process = Mock(returncode=0)
    process.poll.return_value = None
    popen = Mock(return_value=process)
    monkeypatch.setattr(launcher_dialog.subprocess, "Popen", popen)
    return process, popen


def test_child_does_not_block_while_picker_is_open(child, tmp_path):
    process, popen = child
    job = FileDialog(str(tmp_path), suffixes=(".c", ".elf"), parent_bounds=(120, 180, 1120, 860))
    command = popen.call_args.args[0]
    assert command[0] == sys.executable
    assert json.loads(command[-1])["suffixes"] == [".c", ".elf"]
    assert json.loads(command[-1])["parent_bounds"] == [120, 180, 1120, 860]
    for _ in range(10):
        assert job.poll() is None
    process.wait.assert_not_called()
    assert not job.output.closed
    job.cancel()
    process.terminate.assert_called_once()
    assert job.output.closed


@pytest.mark.parametrize("path", ["", "/tmp/中文 folder/hello world.c"])
def test_child_returns_selection_or_cancel_and_cleans_up(child, tmp_path, path):
    process, _ = child
    job = FileDialog(str(tmp_path))
    job.output.write(json.dumps({"path": path}).encode())
    process.poll.return_value = 0
    assert job.poll() == path
    assert job.output.closed


@pytest.mark.parametrize(
    "payload", [b"", b"traceback", b"[]", b'{"path": 12}', b'{"error": "no Tk"}']
)
def test_child_reports_failures_without_hanging(child, tmp_path, payload):
    process, _ = child
    job = FileDialog(str(tmp_path))
    job.output.write(payload)
    process.poll.return_value = 0
    with pytest.raises(RuntimeError):
        job.poll()
    assert job.output.closed


def test_cancel_kills_unresponsive_child(child, tmp_path):
    process, _ = child
    process.wait.side_effect = [subprocess.TimeoutExpired("dialog", 1), 0]
    job = FileDialog(str(tmp_path))
    job.cancel()
    process.terminate.assert_called_once()
    process.kill.assert_called_once()
    assert job.output.closed


def test_spawn_failure_closes_output(child, tmp_path, monkeypatch):
    _, popen = child
    output = Mock()
    monkeypatch.setattr(launcher_dialog, "TemporaryFile", lambda: output)
    popen.side_effect = OSError("cannot start process")
    with pytest.raises(OSError):
        FileDialog(str(tmp_path))
    output.close.assert_called_once()


def test_worker_serializes_utf8_path(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["launcher_dialog.py", '{"initial": "test"}'])
    monkeypatch.setattr(launcher_dialog, "choose_path", lambda **kwargs: "中文 folder/main.c")
    launcher_dialog.main()
    assert json.loads(capsys.readouterr().out) == {"path": "中文 folder/main.c"}
