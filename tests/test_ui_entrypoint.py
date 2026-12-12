"""Project startup delegates to the UI without opening windows during tests."""

import subprocess
import sys
from pathlib import Path

import pytest

from src import main as entry
from src.ui import main as ui_entry


def test_project_delegates_arguments_and_return_value(monkeypatch):
    seen = []

    def launch(argv):
        seen.append(argv)
        return 7

    monkeypatch.setattr(ui_entry, "main", launch)
    arguments = []
    assert entry.main(arguments) == 7
    assert seen == [arguments]


@pytest.mark.parametrize("module", ["src.main", "src.ui.main"])
def test_help_does_not_require_opening_a_window(module):
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-B", "-m", module, "--help"],
        cwd=root,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "programs are selected in the UI" in result.stdout
    assert "--example" not in result.stdout
