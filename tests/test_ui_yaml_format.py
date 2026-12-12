"""UI YAML loading must not interpret scalar types or normalize spelling."""

import pytest

from src.ui.yaml_format import load_ui_yaml


def test_yaml_scalars_remain_strings(tmp_path):
    path = tmp_path / "settings.yaml"
    path.write_text(
        "paths:\n  program: ''\nconfig:\n  system:\n    use_cache: true\n"
        "    max_cycles: null\n  imem:\n    base_address: 0x00000000\n"
        "  dmem:\n    read_latency: '020'\n",
        encoding="utf-8",
    )
    values = load_ui_yaml(path)
    assert values["paths"]["program"] == ""
    assert values["config"]["system"] == {"use_cache": "true", "max_cycles": "null"}
    assert values["config"]["imem"]["base_address"] == "0x00000000"
    assert values["config"]["dmem"]["read_latency"] == "020"


@pytest.mark.parametrize("text", ["", "# empty config\n"])
def test_empty_yaml_uses_defaults(tmp_path, text):
    path = tmp_path / "empty.yaml"
    path.write_text(text, encoding="utf-8")
    assert load_ui_yaml(path) == {}
