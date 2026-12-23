"""Launcher fields and YAML serialization for the local component configs."""

from dataclasses import asdict
from pathlib import Path

from src.config import Config, parse_size
from src.config.instruction import DEFAULT_INSTRUCTION_LATENCIES
from src.ui.launcher_widgets import Value
from src.ui.yaml_format import (
    dump_yaml,
    merge_text,
    parse_integer,
    preserve_integer_literals,
    typed_values,
)

SIZE_FIELDS = {
    "imem": ("size",),
    "dmem": ("size", "stack_size"),
    "cache": ("capacity_bytes", "line_size_bytes"),
}
CHOICES = {
    ("system", "num_cores"): (1, 2, 3, 4),
    ("cache", "replacement"): ("LRU", "RANDOM"),
}
SECTIONS = {
    "system": (
        "System",
        "Execution",
        "Hart count and random seed.",
    ),
    "imem": ("IMEM", "Instruction memory", "Address layout for executable instructions."),
    "dmem": ("DMEM", "Data memory", "Storage, access latency and each Hart's stack."),
    "cache": ("Cache", "L1 data cache", "Private cache geometry and replacement policy."),
    "bus": ("Bus", "Memory interconnect", "Separate request and response transfer delays."),
    "instruction": (
        "Instructions",
        "Instruction latency",
        "Execute delay per instruction; e.g. ADD = 1 cycle. Integer >= 0.",
    ),
}
FIELD_INFO = {
    "num_cores": ("Harts", "Number of Harts; e.g. 2. Integer from 1 to 4."),
    "stack_size": (
        "Stack per Hart",
        "Private stack capacity; e.g. 1KiB.\nPositive 16B multiple; all stacks + data must fit DMEM.",
    ),
    "num_sets": ("Sets", "Number of sets; e.g. 32. Power of two, >= 1."),
    "capacity_bytes": (
        "Capacity",
        "Sets × Ways × line size; e.g. 32 × 2 × 16B = 1KiB. Read only.",
    ),
    "line_size_bytes": ("Cache line size", "Bytes per line; e.g. 16B. Power of two, >= 4B."),
    "associativity": ("Ways", "Lines per set; e.g. 2. Power of two, >= 1."),
    "lookup_latency": ("Lookup latency", "Local Cache access delay; e.g. 1 cycle. Integer >= 0."),
    "snoop_latency": ("Snoop latency", "Coherence lookup delay; e.g. 1 cycle. Integer >= 0."),
    "request_latency": ("Request latency", "Request transfer delay; e.g. 1 cycle. Integer >= 0."),
    "response_latency": ("Response latency", "Response transfer delay; e.g. 0 cycles. Integer >= 0."),
    "read_latency": ("Read latency", "DMEM read / LR delay; e.g. 20 cycles. Integer >= 0."),
    "write_latency": ("Write latency", "DMEM write / SC delay; e.g. 20 cycles. Integer >= 0."),
    "seed": ("Random seed", "Reproduce random choices; e.g. 0. Integer >= 0."),
    "replacement": ("Replacement", "Choose a line to replace; e.g. LRU. LRU or RANDOM."),
}
MEMORY_FIELD_INFO = {
    ("imem", "base_address"): (
        "Base address", "Instruction start address; e.g. 0x00000000.\nAlign to 4B; range must fit RV32.",
    ),
    ("imem", "size"): (
        "Memory size", "Instruction capacity; e.g. 16KiB.\nPower of two, >= 4B; must fit the program.",
    ),
    ("dmem", "base_address"): (
        "Base address",
        "Data start address; e.g. 0x80000000.\nEnd: 16B aligned. With Cache: start aligned to line size.",
    ),
    ("dmem", "size"): (
        "Memory size",
        "Data capacity; e.g. 64KiB.\nPower of two; fit RV32. With Cache: multiple of line size.",
    ),
}


def field_info(section, key):
    return MEMORY_FIELD_INFO.get((section, key), FIELD_INFO.get(key, (key, "")))


HIDDEN_SYSTEM_FIELDS = ("max_cycles", "use_cache", "protocol")


def size_text(value: int) -> str:
    if value % 1024 == 0:
        return f"{value // 1024}KiB"
    return f"{value}B"


def config_to_mapping(config: Config, *, source: dict | None = None) -> dict:
    mapping = {
        "system": asdict(config.system),
        "imem": asdict(config.imem),
        "dmem": asdict(config.dmem),
        "cache": asdict(config.cache),
        "bus": asdict(config.bus),
        "display": asdict(config.display),
        "instruction": {
            "latency": {op: config.instruction.latency(op) for op in DEFAULT_INSTRUCTION_LATENCIES}
        },
    }
    mapping["system"].pop("keeping_event")
    preserve_integer_literals(mapping, source or {})
    for section, keys in SIZE_FIELDS.items():
        original = (source or {}).get(section, {})
        if section == "cache" and source and "l1d" in source:
            original = {
                "capacity_bytes": source["l1d"].get("size"),
                "line_size_bytes": source["l1d"].get("line_size"),
            }
        for key in keys:
            value = mapping[section][key]
            literal = original.get(key)
            mapping[section][key] = (
                literal
                if isinstance(literal, str) and parse_size(literal) == value
                else size_text(value)
            )
    return mapping


def save_yaml(config: Config, path: Path, *, source: dict | None = None) -> None:
    config.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(dump_yaml(config_to_mapping(config, source=source)), encoding="utf-8")


class ConfigForm:
    def __init__(self):
        self.variables = {}
        self.schema = config_to_mapping(Config())
        self.defaults = {section: values.copy() for section, values in self.schema.items()}
        self.defaults.pop("display")
        for key in HIDDEN_SYSTEM_FIELDS:
            self.defaults["system"].pop(key)
        for section, values in self.defaults.items():
            if section == "instruction":
                values = values["latency"]
            elif section == "cache":
                values = dict.fromkeys(
                    (
                        "num_sets",
                        "associativity",
                        "line_size_bytes",
                        "capacity_bytes",
                        *(
                            key
                            for key in values
                            if key not in ("associativity", "line_size_bytes", "capacity_bytes")
                        ),
                    )
                )
            for key in values:
                self.variables[section, key] = Value()
        self.show(Config())

    def show(self, config: Config | dict) -> None:
        if not isinstance(config, (Config, dict)):
            raise TypeError("the config root must be a mapping")
        supplied = config_to_mapping(config) if isinstance(config, Config) else config.copy()
        # General simulator configs may include this runtime setting. The UI
        # always uses keeping_event=0 and neither exposes nor exports it.
        if isinstance(supplied.get("system"), dict):
            supplied["system"] = supplied["system"].copy()
            supplied["system"].pop("keeping_event", None)
        # Retain legacy field aliases without parsing their values.
        if "l1d" in supplied:
            if "cache" in supplied:
                raise ValueError("use either l1d or cache, not both")
            cache = supplied.pop("l1d")
            if not isinstance(cache, dict):
                raise TypeError("l1d must be a mapping")
            aliases = {
                "size": "capacity_bytes",
                "line_size": "line_size_bytes",
                "assoc": "associativity",
            }
            supplied["cache"] = {aliases.get(key, key): value for key, value in cache.items()}
        self._raw = merge_text(self.schema, supplied)
        for section, defaults in self.defaults.items():
            values = self._raw[section]
            if section == "instruction":
                values = values["latency"]
                defaults = defaults["latency"]
            for key in defaults:
                self.variables[section, key].set(values[key])
        cache = self._raw["cache"]
        try:
            capacity = parse_size(cache["capacity_bytes"])
            line = parse_size(cache["line_size_bytes"])
            ways = parse_integer(cache["associativity"])
            sets, remainder = divmod(capacity, line * ways)
            if remainder or sets < 1:
                raise ValueError("cache must contain whole sets")
            self.variables["cache", "num_sets"].set(sets)
        except (ValueError, TypeError, ZeroDivisionError):
            self.variables["cache", "num_sets"].set("")

    def update_cache_capacity(self, *, strict=False):
        """Derive data capacity from UI-only sets, ways and bytes per line."""
        try:
            values = (
                ("Sets", parse_integer(self.variables["cache", "num_sets"].get().strip()), 1),
                ("Ways", parse_integer(self.variables["cache", "associativity"].get().strip()), 1),
                (
                    "Cache line size",
                    parse_size(self.variables["cache", "line_size_bytes"].get()),
                    4,
                ),
            )
            for name, value, minimum in values:
                if value < minimum or value & (value - 1):
                    raise ValueError(f"{name} must be a power of two, at least {minimum}")
            capacity = values[0][1] * values[1][1] * values[2][1]
            field = self.variables["cache", "capacity_bytes"]
            try:
                unchanged = parse_size(field.get()) == capacity
            except ValueError:
                unchanged = False
            if not unchanged:
                field.set(size_text(capacity))
        except (ValueError, TypeError) as error:
            if strict:
                raise ValueError(f"cache geometry: {error}") from error
            self.variables["cache", "capacity_bytes"].set("--")

    def read(self) -> Config:
        mapping = typed_values(self.field_literals(), self.schema)
        config = Config.from_mapping(mapping)
        if not 1 <= config.system.num_cores <= 4:
            raise ValueError("UI supports 1 to 4 Harts")
        return config

    def field_literals(self) -> dict:
        """Snapshot all raw strings, including settings without a visible field."""
        self.update_cache_capacity(strict=True)
        literals = merge_text(self.schema, self._raw)
        for (section, key), variable in self.variables.items():
            if (section, key) == ("cache", "num_sets"):
                continue  # UI input only; existing YAML stores the computed capacity.
            values = literals[section]
            if section == "instruction":
                values = values["latency"]
            values[key] = variable.get()
        return literals
