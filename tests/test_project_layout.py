"""Verify relocated entry points, UI paths and external source discovery."""

import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import yaml

from src.ui.launcher import ROOT, default_paths
from src.ui.toolchain import COMPILER_SCRIPT, source_root


def test_new_root_and_compiler_script():
    assert ROOT == Path(__file__).resolve().parents[1]
    assert COMPILER_SCRIPT == ROOT / "src/compiler/compile.py"
    assert COMPILER_SCRIPT.is_file()
    assert Path(default_paths(ROOT)["include"]).is_relative_to(ROOT / ".toolchains")


def test_entry_help_has_no_example_or_old_package():
    result = subprocess.run(
        [sys.executable, "-B", "-m", "src.main", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0
    assert "--example" not in result.stdout
    assert "launcher" in result.stdout


def test_settings_reference_relocated_tools():
    for name in ("default_settings.yaml", "last_settings.yaml"):
        settings = yaml.safe_load((ROOT / "src/ui/config" / name).read_text(encoding="utf-8"))
        for key in ("include", "libc", "copyright"):
            assert "/rvoch-v2/.toolchains/" in settings["paths"][key]
        assert "rvcoh_wdfw" not in str(settings)


def test_external_elf_discovers_source_root_without_fixed_repository(tmp_path):
    source = tmp_path / "programs/case/main.c"
    source.parent.mkdir(parents=True)
    source.write_text("int main(void) { return 0; }", encoding="utf-8")
    elf = source.with_suffix(".elf")
    image = SimpleNamespace(source_ranges=[SimpleNamespace(path="programs/case/main.c")])
    assert source_root(elf, image) == tmp_path
