"""Configuration defaults, YAML loading and external input validation."""

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from src.config.bus import BusConfig
from src.config.cache import CacheConfig
from src.config.display import DisplayConfig
from src.config.instruction import InstructionConfig
from src.config.memory import DmemConfig, ImemConfig
from src.config.system import SystemConfig

CONFIG_SECTIONS = {"system", "imem", "dmem", "bus", "display", "instruction", "cache"}
SIZE_WITH_UNIT = re.compile(r"([1-9][0-9]*)(B|KiB|MiB)")
POWER_OF_TWO_SIZE = re.compile(r"2\^([0-9]+)")


@dataclass(frozen=True)
class Config:
    """Merged settings used to construct the local simulator's components."""

    system: SystemConfig = field(default_factory=SystemConfig)
    imem: ImemConfig = field(default_factory=ImemConfig)
    dmem: DmemConfig = field(default_factory=DmemConfig)
    bus: BusConfig = field(default_factory=BusConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    instruction: InstructionConfig = field(default_factory=InstructionConfig)
    cache: CacheConfig = field(default_factory=CacheConfig)

    @classmethod
    def from_mapping(cls, values: dict) -> "Config":
        """Override only supplied YAML fields, then validate the complete config."""
        if not isinstance(values, dict):
            raise TypeError("the config root must be a mapping")
        unknown = values.keys() - CONFIG_SECTIONS
        if unknown:
            raise ValueError(f"unknown config sections: {unknown}")
        config = cls(
            system=SystemConfig(**_section(values, "system")),
            imem=ImemConfig(**_section(values, "imem", ("size",))),
            dmem=DmemConfig(**_section(values, "dmem", ("size", "stack_size"))),
            bus=BusConfig(**_section(values, "bus")),
            display=DisplayConfig(**_section(values, "display")),
            instruction=InstructionConfig(**_section(values, "instruction")),
            cache=CacheConfig(**_section(values, "cache", ("capacity_bytes", "line_size_bytes"))),
        )
        config.validate()
        return config

    def validate(self) -> None:
        """Validate component settings; ELF/stack capacity is checked by Loader."""
        self.system.validate()
        self.imem.validate()
        self.dmem.validate()
        self.bus.validate()
        self.display.validate()
        self.instruction.validate()
        self.cache.validate()


def load_config(path: str | Path) -> Config:
    """Read a scenario YAML; an empty file selects the defaults."""
    with Path(path).open(encoding="utf-8") as config_file:
        values = yaml.safe_load(config_file)
    if isinstance(values, dict) and "l1d" in values:
        if "cache" in values:
            raise ValueError("use either l1d or cache, not both")
        cache = _section(values, "l1d")
        for original, local in (
            ("size", "capacity_bytes"),
            ("line_size", "line_size_bytes"),
            ("assoc", "associativity"),
        ):
            if original in cache:
                cache[local] = cache.pop(original)
        values.pop("l1d")
        values["cache"] = cache
    return Config.from_mapping({} if values is None else values)


def parse_size(value: str) -> int:
    """Convert B/KiB/MiB or 2^x strings to a byte count."""
    if not isinstance(value, str):
        raise TypeError("sizes must be strings such as '16B', '16KiB', or '2^4'")
    if match := SIZE_WITH_UNIT.fullmatch(value):
        scale = {"B": 1, "KiB": 1024, "MiB": 1024 * 1024}[match[2]]
        return int(match[1]) * scale
    if match := POWER_OF_TWO_SIZE.fullmatch(value):
        return 1 << int(match[1])
    raise ValueError(f"invalid size {value!r}; use B, KiB, MiB, or '2^x'")


def _section(values: dict, name: str, sizes: tuple[str, ...] = ()) -> dict:
    section = values.get(name, {})
    if not isinstance(section, dict):
        raise TypeError(f"{name} must be a mapping")
    section = section.copy()
    for key in sizes:
        if key in section:
            section[key] = parse_size(section[key])
    return section
