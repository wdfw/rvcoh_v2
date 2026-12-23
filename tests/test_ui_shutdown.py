"""Window X closes the application and its owned helpers, without reopening Launcher."""

import subprocess
import sys
import threading
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest

from src.config import Config
from src.ui import build_process, launcher, window
from src.ui.build_process import BuildProcess
from src.ui.toolchain import CompileResult
from tests.test_launcher_layout import app  # noqa: F401


@pytest.mark.parametrize("event_type", [pygame.QUIT, pygame.WINDOWCLOSE])
def test_simulator_close_returns_application_exit_reason(app, monkeypatch, event_type):  # noqa: F811
    monkeypatch.setattr(pygame.event, "get", lambda: [pygame.event.Event(event_type)])
    simulator = Mock()
    assert window.run_window(simulator, "close test") == "close"
    simulator.update.assert_not_called()
    assert not pygame.display.get_init()


def test_simulator_x_closes_launcher_and_owned_helpers_without_reopening(app, monkeypatch):  # noqa: F811
    elf = Path(__file__).resolve().parents[1] / "example/hello_world/build/main.elf"
    preview, picker = Mock(), Mock()
    app.layout_window, app.dialog = preview, picker
    reopen = Mock()
    monkeypatch.setattr(app, "open_display", reopen)

    def close_simulator(*args):
        pygame.quit()
        return "close"

    monkeypatch.setattr(launcher, "run_window", close_simulator)
    app._run(CompileResult(True, elf, elf.parent.parent, ""), Config())
    assert app.closed
    preview.cancel.assert_called_once()
    picker.cancel.assert_called_once()
    reopen.assert_not_called()
    assert not pygame.display.get_init()


@pytest.mark.parametrize("failure", ["invalid_config", "save_error", "busy"])
def test_launcher_x_always_closes_even_if_busy_or_settings_invalid(app, monkeypatch, failure):  # noqa: F811
    compiler, preview, picker = Mock(), Mock(), Mock()
    app.build_process, app.layout_window, app.dialog = compiler, preview, picker
    if failure == "invalid_config":
        monkeypatch.setattr(app, "apply_config_path", lambda: False)
    elif failure == "save_error":
        monkeypatch.setattr(app, "_remember", lambda *args: False)
    else:
        app.busy = True
    app.close()
    app.close()
    assert app.closed and not app.busy
    compiler.cancel.assert_called_once()
    preview.cancel.assert_called_once()
    picker.cancel.assert_called_once()
    app.results.put(CompileResult(True, None, Path("."), "late result"))
    app._poll()
    assert not app.results.empty()


def test_cancel_before_spawn_cannot_leave_a_compiler_running(monkeypatch):
    owner = BuildProcess()
    spawn = Mock()
    monkeypatch.setattr(build_process.subprocess, "Popen", spawn)
    owner.cancel()
    with pytest.raises(OSError, match="cancelled"):
        owner.run([sys.executable], capture_output=True, timeout=1)
    spawn.assert_not_called()


def test_cancel_stops_owned_running_process_and_worker(monkeypatch):
    owner = BuildProcess()
    started = threading.Event()
    original = subprocess.Popen

    def spawn(*args, **kwargs):
        process = original(*args, **kwargs)
        started.set()
        return process

    monkeypatch.setattr(build_process.subprocess, "Popen", spawn)
    results = []

    def run():
        try:
            owner.run(
                [sys.executable, "-c", "import time; time.sleep(30)"],
                capture_output=True,
                timeout=40,
                text=True,
            )
        except OSError as error:
            results.append(str(error))

    worker = threading.Thread(target=run)
    worker.start()
    try:
        assert started.wait(timeout=5)
        owner.cancel()
        worker.join(timeout=5)
        assert not worker.is_alive()
        assert owner.process.poll() is not None
        assert results == ["Compilation cancelled"]
    finally:
        owner.cancel()
        worker.join(timeout=5)


def test_completed_build_returns_output_and_cancel_is_harmless():
    owner = BuildProcess()
    result = owner.run(
        [sys.executable, "-c", "print('built')"], capture_output=True, timeout=5, text=True
    )
    assert result.returncode == 0 and result.stdout.strip() == "built"
    owner.cancel()
