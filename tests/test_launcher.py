"""Local launcher config round trips, compiler invocation and pygame actions."""

import os
import subprocess
import threading
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock

import pygame
import pytest
import yaml

from src.config import Config, load_config
from src.ui import launcher, toolchain
from src.ui.config_form import ConfigForm, config_to_mapping, save_yaml
from src.ui.yaml_format import load_ui_yaml
from tests.program_paths import EXAMPLE_ROOT, PROGRAMS, fixture_config

ROOT = Path(__file__).resolve().parents[1]
CASE = PROGRAMS / "scenarios/c_std"


def test_all_config_fields_round_trip(tmp_path):
    config = Config()
    config = replace(
        config,
        imem=replace(config.imem, base_address=0x1000),
        cache=replace(config.cache, replacement="RANDOM"),
        system=replace(config.system, seed=17),
    )
    save_yaml(config, tmp_path / "config.yaml")
    assert config_to_mapping(load_config(tmp_path / "config.yaml")) == config_to_mapping(config)
    assert len(config_to_mapping(config)["instruction"]["latency"]) == 58


def test_command_uses_user_interface_and_config_bases(tmp_path):
    settings = dict(
        python="python3", cc="gcc path", objdump="dump path", include="inc path", libc="lib path"
    )
    config = Config()
    command = toolchain.compiler_command(tmp_path / "main.c", tmp_path, config, settings)
    assert command[:3] == ["python3", "-B", str(toolchain.COMPILER_SCRIPT)]
    assert command[5:9] == ["gcc path", "dump path", "inc path", "lib path"]
    assert command[-4:] == ["--imem-base", "0x0", "--dmem-base", "0x80000000"]
    settings.update(linker="my linker.ld", startup="custom.S", copyright="LICENSE")
    command = toolchain.compiler_command(tmp_path / "main.c", tmp_path, config, settings)
    assert "--linker" not in command and "--startup" not in command
    assert command[-6:] == [
        "--imem-base",
        "0x0",
        "--dmem-base",
        "0x80000000",
        "--copyright",
        "LICENSE",
    ]


def test_launcher_ignores_legacy_linker_and_startup_paths(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    settings = load_ui_yaml(app.settings_path)
    settings["paths"].update(linker="old/link.ld", startup="old/crt0.S")
    app._show_settings(settings)
    assert "linker" not in app.variables and "startup" not in app.variables
    assert "copyright" in app.variables
    values = {key: variable.get() for key, variable in app.variables.items()}
    assert app._remember(app.form.read(), values)
    paths = load_ui_yaml(app.settings_path)["paths"]
    assert "linker" not in paths and "startup" not in paths


@pytest.mark.parametrize("existing_config", [False, True])
def test_compile_leaves_output_config_untouched(tmp_path, monkeypatch, existing_config):
    settings = dict(python="python3", cc="gcc", objdump="objdump", include="include", libc="libc")
    target = tmp_path / "config.yaml"
    if existing_config:
        target.write_text("existing config", encoding="utf-8")

    def run(command, **kwargs):
        assert "shell" not in kwargs and kwargs["capture_output"]
        tmp_path.joinpath("main.elf").write_bytes((CASE / "main.elf").read_bytes())
        return subprocess.CompletedProcess(command, 0, "compiled\n", "")

    monkeypatch.setattr(toolchain.subprocess, "run", run)
    config = load_config(fixture_config(CASE))
    result = toolchain.build_program(str(CASE / "main.c"), str(tmp_path), config, settings)
    assert result.ok and result.elf == tmp_path / "main.elf"
    assert result.source_root == CASE
    if existing_config:
        assert target.read_text(encoding="utf-8") == "existing config"
    else:
        assert not target.exists()
    assert "Saved" not in result.log


@pytest.mark.parametrize("failure", ["compile", "timeout", "config", "mismatch"])
def test_failed_build_does_not_publish_config(tmp_path, monkeypatch, failure):
    settings = dict(python="python3", cc="gcc", objdump="dump", include="inc", libc="libc")
    target = tmp_path / "config.yaml"
    target.write_text("old", encoding="utf-8")
    config = load_config(fixture_config(CASE))
    if failure == "config":
        config = replace(config, bus=replace(config.bus, request_latency=-1))
    if failure == "mismatch":
        config = replace(config, imem=replace(config.imem, base_address=0x1000))

    def run(command, **kwargs):
        if failure == "timeout":
            raise subprocess.TimeoutExpired(command, 390)
        if failure == "mismatch":
            (tmp_path / "main.elf").write_bytes((CASE / "main.elf").read_bytes())
        return subprocess.CompletedProcess(
            command, 0 if failure == "mismatch" else 1, "", "bad compile"
        )

    monkeypatch.setattr(toolchain.subprocess, "run", run)
    result = toolchain.build_program(str(CASE / "main.c"), str(tmp_path), config, settings)
    assert not result.ok and result.elf is None
    assert target.read_text(encoding="utf-8") == "old"


def test_elf_needs_no_compiler(tmp_path):
    result = toolchain.build_program(str(CASE / "main.elf"), str(tmp_path), Config(), {})
    assert result.ok and not (tmp_path / "config.yaml").exists()


@pytest.fixture(scope="module")
def window():
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    launcher.Launcher.open_display()
    yield pygame.display.get_surface()
    pygame.quit()


def test_form_round_trip_and_edits(window):
    form = ConfigForm()
    assert ("system", "keeping_event") not in form.variables
    assert ("system", "max_cycles") not in form.variables
    config = load_config(fixture_config(CASE))
    form.show(config)
    assert config_to_mapping(form.read()) == config_to_mapping(config)
    form.variables["imem", "base_address"].set("0x1000")
    form.variables["instruction", "AMOADD.W"].set("0")
    assert form.read().imem.base_address == 0x1000
    assert form.read().instruction.latency("AMOADD.W") == 0
    form.variables["system", "num_cores"].set("5")
    with pytest.raises(ValueError, match="1 to 4"):
        form.read()


def test_form_hides_display_but_preserves_loaded_value(window):
    form = ConfigForm()
    assert "display" not in form.defaults
    assert not any(section == "display" for section, _ in form.variables)
    config = Config()
    config = replace(config, display=replace(config.display, address_format="08X"))
    form.show(config)
    assert form.read().display.address_format == "08X"
    form.show(Config())
    assert form.read().display == Config().display


@pytest.mark.parametrize("use_cache", [False, True])
@pytest.mark.parametrize("protocol", ["NONE", "MSI", "MESI", "MOESI"])
def test_cache_mode_is_hidden_but_preserved(window, use_cache, protocol):
    form = ConfigForm()
    for key in ("use_cache", "protocol"):
        assert ("system", key) not in form.variables
    config = Config()
    config = replace(config, system=replace(config.system, use_cache=use_cache, protocol=protocol))
    form.show(config)
    assert form.read().system == config.system
    form.show(Config())
    assert form.read().system == Config().system


def test_hidden_cycle_limit_is_preserved_from_yaml(window):
    form = ConfigForm()
    config = Config()
    form.show(replace(config, system=replace(config.system, max_cycles=12345)))
    assert ("system", "max_cycles") not in form.variables
    assert form.read().system.max_cycles == 12345
    form.show(Config())
    assert form.read().system.max_cycles is None


def test_dmem_form_exposes_two_latencies_and_rejects_old_field(window):
    form = ConfigForm()
    assert ("dmem", "latency") not in form.variables
    form.show({"dmem": {"read_latency": "0x0003", "write_latency": "7"}})
    assert form.variables["dmem", "read_latency"].get() == "0x0003"
    assert form.variables["dmem", "write_latency"].get() == "7"
    assert form.read().dmem.read_latency == 3
    assert form.read().dmem.write_latency == 7
    with pytest.raises(ValueError, match="latency"):
        form.show({"dmem": {"latency": "3"}})


def test_launcher_actions_and_return(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    assert app.read_config(fixture_config(CASE))
    app.variables["program"].set(str(CASE / "main.elf"))
    app.variables["output"].set(str(tmp_path / "output"))
    assert not app.busy
    app.compile()
    assert app.busy
    result = app.results.get(timeout=10)
    app.results.put(result)
    app._poll()
    assert result.ok and not app.busy
    assert not (tmp_path / "output/config.yaml").exists()
    observed = []
    monkeypatch.setattr(
        launcher, "run_window", lambda model, title: observed.append(model.sources.root)
    )
    app._run(result, Config())
    assert observed == [EXAMPLE_ROOT]


def test_main_opens_launcher(monkeypatch):
    from src import main as entry

    calls = []
    monkeypatch.setattr(launcher, "main", lambda: calls.append(True))
    assert entry.main([]) == 0 and calls == [True]


def test_local_toolchain_defaults(monkeypatch):
    monkeypatch.setattr(launcher.shutil, "which", lambda name: f"/usr/bin/{name}")
    paths = launcher.default_paths(ROOT)
    assert paths["cc"] == "/usr/bin/riscv64-unknown-elf-gcc"
    assert paths["objdump"] == "/usr/bin/riscv64-unknown-elf-objdump"
    assert Path(paths["include"]).is_dir()
    assert Path(paths["libc"]).is_file()
    assert Path(paths["copyright"]).is_file()
    assert not paths.get("linker") and not paths.get("startup")


def test_config_path_loads_once_and_keeps_form_edits(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    assert "config" in app.variables and not hasattr(app, "scenario")
    app.variables["config"].set(str(fixture_config(CASE)))
    assert app.apply_config_path()
    assert config_to_mapping(app.form.read()) == config_to_mapping(
        load_config(fixture_config(CASE))
    )
    app.form.variables["dmem", "read_latency"].set("7")
    assert app.apply_config_path() and app.form.read().dmem.read_latency == 7
    app.variables["config"].set(str(tmp_path / "missing.yaml"))
    app.compile()
    assert not app.busy and "error:" in app.log.get()
    app.reset_config()
    assert app.variables["config"].get() == str(tmp_path / "missing.yaml")
    assert app.apply_config_path()
    assert config_to_mapping(app.form.read()) == config_to_mapping(Config())


def test_first_settings_copy_defaults_exactly(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    assert app.settings_path.parent == tmp_path / "src/ui/config"
    assert app.settings_path.read_bytes() == app.default_settings_path.read_bytes()
    assert yaml.safe_load(app.settings_path.read_text())["config"] == config_to_mapping(Config())


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_missing_last_settings_copies_and_loads_every_default_path(window, tmp_path, newline):
    folder = tmp_path / "src/ui/config"
    folder.mkdir(parents=True)
    paths = {
        "program": "/mnt/d/RISC Emulator/example/hello_world/main.c",
        "config": "/mnt/d/RISC Emulator/example/hello_world/config.yaml",
        "output": "/mnt/d/RISC Emulator/example/hello_world/build",
        "python": "/usr/bin/python3",
        "cc": "/usr/bin/riscv64-unknown-elf-gcc",
        "objdump": "/usr/bin/riscv64-unknown-elf-objdump",
        "include": "/usr/lib/picolibc/riscv64-unknown-elf/include",
        "libc": "/usr/lib/picolibc/riscv64-unknown-elf/lib/rv32im/ilp32/libc.a",
        "copyright": "",
    }
    preset = "# Preserve the whole preset\n" + yaml.safe_dump(
        {"paths": paths, "config": {"system": {"num_cores": 3, "seed": 17}}}
    )
    original = preset.replace("\n", newline).encode("utf-8")
    defaults = folder / "default_settings.yaml"
    defaults.write_bytes(original)
    app = launcher.Launcher(root=tmp_path)
    assert app.settings_path.read_bytes() == original == defaults.read_bytes()
    assert {key: value.get() for key, value in app.variables.items()} == paths
    assert app.loaded_config_path == paths["config"]
    assert app.form.read().system.num_cores == 3
    assert app.form.read().system.seed == 17


def test_real_preset_loads_without_overwriting_paths_or_settings(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    saved = app.settings_path.read_bytes()
    defaults = app.default_settings_path.read_bytes()
    app.variables["program"].set("keep-program.c")
    app.variables["cc"].set("keep-gcc")
    path = ROOT / "src/ui/config/real_settings.yaml"
    assert app.read_config(path)
    assert config_to_mapping(app.form.read()) == config_to_mapping(load_config(path))
    assert app.variables["program"].get() == "keep-program.c"
    assert app.variables["cc"].get() == "keep-gcc"
    assert app.settings_path.read_bytes() == saved
    assert app.default_settings_path.read_bytes() == defaults


def test_defaults_restores_only_config_and_keeps_all_current_paths(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    settings = yaml.safe_load(app.default_settings_path.read_text())
    settings["config"]["bus"]["request_latency"] = 8
    settings["config"]["cache"]["line_size_bytes"] = "16B"
    settings["config"]["cache"]["capacity_bytes"] = "1024B"
    settings["config"]["imem"]["size"] = "2^14"
    settings["paths"].update(program="default.c", output="default-output", cc="/default/gcc")
    app.default_settings_path.write_text(yaml.safe_dump(settings))
    original_defaults = app.default_settings_path.read_bytes()
    paths = {key: f"/custom/{key} path" for key in app.variables}
    paths["copyright"] = ""
    selected = tmp_path / "selected.yaml"
    selected.write_text("bus:\n  request_latency: 99\n", encoding="utf-8")
    paths["config"] = f"  {selected}  "
    for key, value in paths.items():
        app.variables[key].set(value)
    app.form.variables["bus", "request_latency"].set("5")
    app.reset_config()
    assert app.form.read().bus.request_latency == 8
    assert app.form.variables["cache", "line_size_bytes"].get() == "16B"
    assert app.form.variables["cache", "capacity_bytes"].get() == "1024B"
    assert app.form.variables["imem", "size"].get() == "2^14"
    assert {key: variable.get() for key, variable in app.variables.items()} == paths
    assert app.default_settings_path.read_bytes() == original_defaults
    assert load_ui_yaml(app.settings_path)["paths"] == paths
    assert app.apply_config_path() and app.form.read().bus.request_latency == 8
    restored = launcher.Launcher(root=tmp_path)
    assert {key: variable.get() for key, variable in restored.variables.items()} == paths
    assert restored.form.read().bus.request_latency == 8
    assert restored.form.variables["cache", "capacity_bytes"].get() == "1024B"
    assert restored.apply_config_path() and restored.form.read().bus.request_latency == 8


def test_close_saves_last_and_reopening_restores_without_merging(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    original_defaults = app.default_settings_path.read_bytes()
    app.variables["cc"].set("/custom/gcc")
    app.variables["copyright"].set("")
    app.variables["program"].set("custom.c")
    app.form.variables["instruction", "MUL"].set("7")
    app.form.variables["cache", "line_size_bytes"].set("16B")
    app.form.variables["cache", "capacity_bytes"].set("2^10")
    app.form.variables["dmem", "size"].set("65536B")
    app.close()
    assert app.closed
    restored = launcher.Launcher(root=tmp_path)
    assert restored.variables["cc"].get() == "/custom/gcc"
    assert restored.variables["copyright"].get() == ""
    assert restored.variables["program"].get() == "custom.c"
    assert restored.form.read().instruction.latency("MUL") == 7
    assert restored.form.variables["cache", "line_size_bytes"].get() == "16B"
    assert restored.form.variables["cache", "capacity_bytes"].get() == "2^10"
    assert restored.form.variables["dmem", "size"].get() == "65536B"
    assert restored.default_settings_path.read_bytes() == original_defaults


@pytest.mark.parametrize("legacy", [False, True])
def test_load_and_save_yaml_preserves_size_spelling(window, tmp_path, monkeypatch, legacy):
    app = launcher.Launcher(root=tmp_path)
    source = (
        {"l1d": {"size": "1024B", "line_size": "2^4"}}
        if legacy
        else {"cache": {"capacity_bytes": "1024B", "line_size_bytes": "2^4"}}
    )
    source["dmem"] = {"size": "65536B", "stack_size": "1KiB"}
    path = tmp_path / "input.yaml"
    path.write_text(yaml.safe_dump(source), encoding="utf-8")
    assert app.read_config(path)
    assert app.form.variables["cache", "capacity_bytes"].get() == "1024B"
    assert app.form.variables["cache", "line_size_bytes"].get() == "2^4"
    assert app.form.variables["dmem", "size"].get() == "65536B"
    app.form.variables["cache", "line_size_bytes"].set("16B")
    saved = tmp_path / "saved.yaml"
    monkeypatch.setattr(
        launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: str(saved))
    )
    app.save_yaml()
    app._poll()
    mapping = yaml.safe_load(saved.read_text(encoding="utf-8"))
    assert mapping["cache"]["capacity_bytes"] == "1024B"
    assert mapping["cache"]["line_size_bytes"] == "16B"
    assert mapping["dmem"]["size"] == "65536B"
    assert load_config(saved).cache.line_size_bytes == 16


@pytest.mark.parametrize("literal", ["0x00000000", "0x00001000", "0x0000AB00", "4096"])
def test_yaml_address_spelling_survives_load_save_and_reopen(
    window, tmp_path, monkeypatch, literal
):
    app = launcher.Launcher(root=tmp_path)
    path = tmp_path / "addresses.yaml"
    path.write_text(f"imem:\n  base_address: {literal}\n", encoding="utf-8")
    assert app.read_config(path)
    assert app.form.variables["imem", "base_address"].get() == literal
    assert type(app.form.read().imem.base_address) is int
    assert app.form.read().imem.base_address == int(literal, 0)
    saved = tmp_path / "saved.yaml"
    monkeypatch.setattr(
        launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: str(saved))
    )
    app.save_yaml()
    app._poll()
    assert f"base_address: {literal}\n" in saved.read_text(encoding="utf-8")
    assert load_config(saved).imem.base_address == int(literal, 0)
    values = {key: variable.get() for key, variable in app.variables.items()}
    assert app._remember(app.form.read(), values)
    restored = launcher.Launcher(root=tmp_path)
    assert restored.form.variables["imem", "base_address"].get() == literal


def test_defaults_preserves_yaml_address_leading_zeros(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    app.default_settings_path.write_text(
        "paths: {}\nconfig:\n  imem:\n    base_address: 0x00000000\n"
        "  dmem:\n    base_address: 0x80000000\n"
        "  cache:\n    line_size_bytes: 16B\n",
        encoding="utf-8",
    )
    app.reset_config()
    assert app.form.variables["imem", "base_address"].get() == "0x00000000"
    assert app.form.variables["dmem", "base_address"].get() == "0x80000000"
    assert app.form.variables["cache", "line_size_bytes"].get() == "16B"
    assert (
        load_ui_yaml(app.settings_path)["config"]
        == load_ui_yaml(app.default_settings_path)["config"]
    )
    restored = launcher.Launcher(root=tmp_path)
    assert restored.form.variables["imem", "base_address"].get() == "0x00000000"


def test_all_fields_display_raw_text_until_config_is_requested(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    path = tmp_path / "literal.yaml"
    path.write_text(
        "system:\n  num_cores: 0x01\n  seed: +0010\nimem:\n  base_address: 0x00000000\n"
        "dmem:\n  read_latency: 0x0014\ncache:\n  line_size_bytes: 16B\n"
        "  associativity: 0x02\n"
        "instruction:\n  latency:\n    ADD: 0x0003\n",
        encoding="utf-8",
    )
    assert app.read_config(path)
    expected = {
        ("system", "num_cores"): "0x01",
        ("imem", "base_address"): "0x00000000",
        ("dmem", "read_latency"): "0x0014",
        ("cache", "line_size_bytes"): "16B",
        ("cache", "associativity"): "0x02",
        ("system", "seed"): "+0010",
        ("instruction", "ADD"): "0x0003",
    }
    for key, text in expected.items():
        assert isinstance(app.form.variables[key].get(), str)
        assert app.form.variables[key].get() == text
    config = app.form.read()
    assert type(config.imem.base_address) is int
    assert config.dmem.read_latency == 20
    assert config.cache.line_size_bytes == 16
    assert config.system.seed == 8
    assert config.instruction.latency("ADD") == 3
    saved = tmp_path / "saved.yaml"
    monkeypatch.setattr(
        launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: str(saved))
    )
    app.save_yaml()
    app._poll()
    assert load_config(saved).system.seed == 8
    assert app.read_config(saved)
    values = {key: variable.get() for key, variable in app.variables.items()}
    assert app._remember(app.form.read(), values)
    restored = launcher.Launcher(root=tmp_path)
    for key, text in expected.items():
        assert restored.form.variables[key].get() == text


@pytest.mark.parametrize("text", ["not-an-integer", "-1"])
def test_loading_defers_scalar_conversion_and_validation(window, tmp_path, text):
    app = launcher.Launcher(root=tmp_path)
    path = tmp_path / "editable.yaml"
    path.write_text(f"dmem:\n  read_latency: {text}\n", encoding="utf-8")
    assert app.read_config(path)
    assert app.form.variables["dmem", "read_latency"].get() == text
    with pytest.raises((ValueError, TypeError)):
        app.form.read()
    app.form.variables["dmem", "read_latency"].set("20")
    assert app.form.read().dmem.read_latency == 20


def test_defaults_and_last_settings_use_their_own_literal_values(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    app.default_settings_path.write_text(
        "paths: {}\nconfig:\n  imem:\n    base_address: 0x00000000\n", encoding="utf-8"
    )
    app.settings_path.write_text(
        "paths: {}\nconfig:\n  imem:\n    base_address: 0\n", encoding="utf-8"
    )
    app._restore()
    assert app.form.variables["imem", "base_address"].get() == "0"
    app.reset_config()
    assert app.form.variables["imem", "base_address"].get() == "0x00000000"


def test_config_browse_and_compile_uses_edited_values(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    monkeypatch.setattr(
        launcher, "FileDialog", lambda *args, **kwargs: Mock(poll=lambda: str(fixture_config(CASE)))
    )
    app._browse("config", False)
    app._poll()
    observed = []
    original_build = launcher.build_program

    def build(program, output, config, values, runner=None):
        observed.append(config)
        return original_build(program, output, config, values, runner)

    monkeypatch.setattr(launcher, "build_program", build)
    assert app.variables["config"].get() == str(fixture_config(CASE))
    app.form.variables["dmem", "read_latency"].set("9")
    app.form.variables["dmem", "write_latency"].set("17")
    app.variables["program"].set(str(CASE / "main.elf"))
    app.variables["output"].set(str(tmp_path / "out"))
    app.compile()
    result = app.results.get(timeout=10)
    app.results.put(result)
    app._poll()
    assert result.ok
    assert observed[0].dmem.read_latency == 9
    assert observed[0].dmem.write_latency == 17


@pytest.mark.parametrize("extension", [".c", ".elf"])
def test_run_button_opens_existing_elf_without_compiling(window, tmp_path, monkeypatch, extension):
    app = launcher.Launcher(root=tmp_path)
    assert app.read_config(fixture_config(CASE))
    app.variables["program"].set(str(CASE / f"main{extension}"))
    app.variables["output"].set(str(CASE) if extension == ".c" else "")
    for key in ("python", "cc", "objdump", "include", "libc"):
        app.variables[key].set("")
    app.form.variables["dmem", "read_latency"].set("9")
    monkeypatch.setattr(launcher, "build_program", lambda *args: pytest.fail("must not compile"))
    observed = []
    monkeypatch.setattr(launcher, "run_window", lambda model, title: observed.append(model))
    app.run()
    assert len(observed) == 1
    assert observed[0].system.config.dmem.read_latency == 9
    assert observed[0].sources.root == (CASE if extension == ".c" else EXAMPLE_ROOT)
    assert not app.busy


@pytest.mark.parametrize("problem", ["missing_elf", "missing_output", "bad_program", "busy"])
def test_run_does_not_compile_missing_inputs(window, tmp_path, monkeypatch, problem):
    app = launcher.Launcher(root=tmp_path)
    assert app.read_config(fixture_config(CASE))
    app.variables["program"].set(str(CASE / "main.c"))
    app.variables["output"].set(str(tmp_path / "missing"))
    if problem == "missing_output":
        app.variables["output"].set("")
    elif problem == "bad_program":
        app.variables["program"].set("")
    elif problem == "busy":
        app.busy = True
    monkeypatch.setattr(launcher, "build_program", lambda *args: pytest.fail("must not compile"))
    monkeypatch.setattr(app, "_run", lambda *args: pytest.fail("must not launch"))
    app.run()
    if problem != "busy":
        assert "error:" in app.log.get()
    if problem == "missing_elf":
        assert "use Compile first" in app.log.get()


def test_compile_completion_never_launches(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    monkeypatch.setattr(app, "_run", lambda *args: pytest.fail("must wait for Run"))
    app.busy = True
    app.results.put(toolchain.CompileResult(True, CASE / "main.elf", CASE, "compiled"))
    app._poll()
    assert not app.busy
    assert not app.busy
    assert "compiled" in app.log.get()


@pytest.mark.parametrize("ok", [False, True])
def test_poll_shows_error_once_and_restores_buttons(window, tmp_path, monkeypatch, ok):
    app = launcher.Launcher(root=tmp_path)
    monkeypatch.setattr(app, "_run", lambda *a: pytest.fail("must not launch"))
    log = "compiler command\nmain.c:7: error: expected ';'\nCompiler exit 1\n"
    app.busy = True
    app.results.put(toolchain.CompileResult(ok, None, Path.cwd(), log))
    app._poll()
    assert not app.busy
    assert app.log.get() == log
    assert (app.message is None) == ok
    if app.message:
        title, message = app.message
        assert title == "Compile failed" and "main.c:7: error:" in message
    app.message = None
    app._poll()
    assert app.message is None


@pytest.mark.parametrize("problem", ["paths", "config", "yaml", "settings"])
def test_preflight_failure_displays_message(window, tmp_path, monkeypatch, problem):
    app = launcher.Launcher(root=tmp_path)
    assert app.read_config(fixture_config(CASE))
    monkeypatch.setattr(app, "_build", lambda *a: pytest.fail("must not compile"))
    if problem != "paths":
        app.variables["program"].set(str(CASE / "main.c"))
        app.variables["output"].set(str(tmp_path / "output"))
    if problem == "config":
        app.form.variables["system", "num_cores"].set("0")
    elif problem == "yaml":
        app.variables["config"].set(str(tmp_path / "missing.yaml"))
    elif problem == "settings":
        app.settings_path = tmp_path  # A directory cannot be overwritten as a settings file.
    app.compile()
    assert not app.busy and app.message is not None
    assert "error" in app.message[1].lower()
    assert not app.busy


@pytest.mark.parametrize("action", ["compile", "run"])
@pytest.mark.parametrize("path_kind", ["blank", "missing", "directory", "deleted"])
def test_compile_and_run_require_config_file(window, tmp_path, monkeypatch, action, path_kind):
    app = launcher.Launcher(root=tmp_path)
    path = tmp_path / "selected.yaml"
    if path_kind == "deleted":
        app.save_config(str(path))
        path.unlink()
    elif path_kind == "directory":
        app.variables["config"].set(str(tmp_path))
    else:
        app.variables["config"].set("  " if path_kind == "blank" else str(path))
    monkeypatch.setattr(app, "_build", Mock())
    monkeypatch.setattr(app, "_run", Mock())
    getattr(app, action)()
    assert not app.busy and app.message is not None
    assert "Config file" in app.message[1]
    app._build.assert_not_called()
    app._run.assert_not_called()


def test_generator_can_save_and_close_without_selected_config(window, tmp_path):
    app = launcher.Launcher(root=tmp_path)
    app.form.variables["bus", "request_latency"].set("7")
    path = tmp_path / "generated.yaml"
    app.save_config(str(path))
    assert app.apply_config_path(required=True)
    assert load_config(path).bus.request_latency == 7
    app.variables["config"].set("")
    app.close()
    assert app.closed


def test_worker_exception_dialog_is_deferred_to_poll(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)

    def fail(*args):
        raise RuntimeError("compiler crashed")

    monkeypatch.setattr(launcher, "build_program", fail)
    worker = threading.Thread(
        target=app._build, args=(Config(), {"program": "main.c", "output": str(tmp_path)})
    )
    worker.start()
    worker.join(timeout=5)
    assert not worker.is_alive() and app.message is None
    app._poll()
    assert app.message is not None
    assert "compiler crashed" in app.log.get()


def test_long_log_is_preserved_but_dialog_is_bounded(window, tmp_path, monkeypatch):
    app = launcher.Launcher(root=tmp_path)
    log = "error: " + "x" * 10000
    app._compile_error(log)
    assert app.log.get() == log
    assert len(app.message[1]) < 1300


def test_assembly_command_ignores_c_library_settings(tmp_path):
    settings = dict(python="python", cc="gcc", objdump="objdump", copyright="missing")
    command = toolchain.compiler_command(tmp_path / "main.s", tmp_path, Config(), settings)
    assert command[5:7] == ["gcc", "objdump"]
    assert command[7:] == ["--imem-base", "0x0", "--dmem-base", "0x80000000"]


def test_assembly_build_and_run_use_build_elf(window, tmp_path, monkeypatch):
    source = tmp_path / "input.s"
    source.write_text(".globl _start\n_start: nop\n", encoding="utf-8")
    output = tmp_path / "build"
    settings = dict(python="python", cc="gcc", objdump="objdump")

    def run(command, **kwargs):
        assert command[3] == str(source)
        output.mkdir()
        (output / "input.elf").write_bytes((CASE / "main.elf").read_bytes())
        return subprocess.CompletedProcess(command, 0, "assembled\n", "")

    monkeypatch.setattr(toolchain.subprocess, "run", run)
    result = toolchain.build_program(str(source), str(output), Config(), settings)
    assert result.ok and result.elf == output / "input.elf"
    assert result.source_root == source.parent
    app = launcher.Launcher(root=tmp_path)
    assert app.read_config(fixture_config(CASE))
    app.variables["program"].set(str(source))
    app.variables["output"].set(str(output))
    for key in ("python", "cc", "objdump", "include", "libc"):
        app.variables[key].set("")
    monkeypatch.setattr(launcher, "build_program", lambda *a: pytest.fail("must not compile"))
    opened = []
    monkeypatch.setattr(app, "_run", lambda result, config: opened.append(result))
    app.run()
    assert len(opened) == 1 and opened[0].elf == output / "input.elf"
    assert opened[0].source_root == source.parent


@pytest.mark.parametrize("extension", [".asm", ".S"])
def test_unsupported_assembly_extensions_are_rejected(tmp_path, extension):
    source = tmp_path / f"main{extension}"
    source.write_text(".globl _start\n_start: nop\n", encoding="utf-8")
    result = toolchain.build_program(str(source), str(tmp_path / "build"), Config(), {})
    assert not result.ok and "choose an existing .c, .s or .elf file" in result.log
