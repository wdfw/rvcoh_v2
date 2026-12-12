"""Explicit byte units work in UI/YAML without bypassing geometry validation."""

import pytest

from src.config import Config, load_config, parse_size


@pytest.mark.parametrize(
    "text,expected",
    [
        ("1B", 1),
        ("4B", 4),
        ("16B", 16),
        ("1024B", 1024),
        ("1KiB", 1024),
        ("16KiB", 16384),
        ("2MiB", 2097152),
        ("2^0", 1),
        ("2^4", 16),
        ("2^10", 1024),
    ],
)
def test_supported_size_units(text, expected):
    assert parse_size(text) == expected


@pytest.mark.parametrize("text", ["0B", "-16B", "1.5B", "16", "16BB", "16b", "1KB"])
def test_invalid_size_still_reports_supported_units(text):
    with pytest.raises(ValueError, match="use B, KiB, MiB"):
        parse_size(text)


def test_byte_units_in_all_size_fields():
    config = Config.from_mapping(
        {
            "imem": {"size": "16384B"},
            "dmem": {"size": "65536B", "stack_size": "1024B"},
            "cache": {"capacity_bytes": "1024B", "line_size_bytes": "16B"},
        }
    )
    assert config.imem.size == 16384
    assert config.dmem.size == 65536 and config.dmem.stack_size == 1024
    assert config.cache.capacity_bytes == 1024 and config.cache.line_size_bytes == 16


def test_legacy_yaml_also_accepts_bytes(tmp_path):
    path = tmp_path / "config.yaml"
    path.write_text("l1d:\n  size: 1024B\n  line_size: 16B\n  assoc: 2\n", encoding="utf-8")
    assert load_config(path).cache.line_size_bytes == 16


@pytest.mark.parametrize("size", ["2B", "12B"])
def test_byte_units_do_not_bypass_cache_constraints(size):
    with pytest.raises(ValueError):
        Config.from_mapping({"cache": {"line_size_bytes": size}})
