"""Locate external ELF fixtures without coupling the application to old examples."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PROGRAMS = Path(
    os.environ.get("RVCOH_TEST_PROGRAMS", PROJECT_ROOT.parent / "rvcoh-main/programs")
).resolve()
EXAMPLE_ROOT = PROGRAMS.parent
MATMUL = PROGRAMS / "scenarios/matmul"


def fixture_config(case: Path) -> Path:
    """Use v2 configs with external ELF fixtures, without modifying the old project."""
    return Path(__file__).parent / "configs" / f"{case.name}.yaml"
