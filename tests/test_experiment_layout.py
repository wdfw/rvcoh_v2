"""Validate the relocated correctness suite and its CLI entry points."""

import subprocess
import sys
from pathlib import Path

import pytest

from experiment.rq6_correctness import run

ROOT = Path(__file__).resolve().parents[1]
SUITE = ROOT / "experiment/rq6_correctness"


def test_all_cases_and_artifacts_are_preserved():
    cases = sorted(path for path in SUITE.iterdir() if path.is_dir() and path.name[:2].isdigit())
    assert [int(path.name[:2]) for path in cases] == list(range(1, 31))
    for case in cases:
        for name in ("main.c", "main_risc.c", "config.yaml", "bin/main", "bin/main_risc.elf"):
            assert (case / name).is_file(), case / name
        assert (case / "build").is_dir()
        assert (case / "output/main.txt").is_file()
        outputs = (
            ("cache", "msi", "mesi", "moesi")
            if case.name in run.COHERENCE_CASES
            else ("main_risc",)
        )
        for mode in outputs:
            assert (case / f"output/{mode}.txt").is_file()


def test_runner_root_still_points_to_v2():
    assert run.ROOT == ROOT
    assert (run.ROOT / "src/compiler/compile.py").is_file()
    assert not (ROOT / "dataset").exists()


@pytest.mark.parametrize(
    "cwd,entry",
    [(ROOT, ["-m", "experiment.rq6_correctness.run"]), (SUITE, ["run.py"])],
)
def test_relocated_cli_help(cwd, entry):
    result = subprocess.run(
        [sys.executable, "-B", *entry, "--help"],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "usage:" in result.stdout
