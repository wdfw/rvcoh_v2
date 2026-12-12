"""Load UI scalars as text; convert only when settings are used."""

from pathlib import Path

import yaml


class IntegerLiteral(int):
    def __new__(cls, value, text):
        instance = super().__new__(cls, value)
        instance.text = text
        return instance


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(
    IntegerLiteral,
    lambda dumper, value: dumper.represent_scalar("tag:yaml.org,2002:int", value.text),
)


def dump_yaml(values):
    return yaml.dump(values, Dumper=_Dumper, sort_keys=False)


def parse_integer(text):
    try:
        return int(text, 0)
    except ValueError:
        # PyYAML also accepts legacy octal such as 010; preserve its numeric meaning.
        try:
            value = yaml.safe_load(text)
        except yaml.YAMLError as error:
            raise ValueError(f"invalid integer {text!r}") from error
        if type(value) is not int:
            raise ValueError(f"invalid integer {text!r}") from None
        return value


def load_ui_yaml(path):
    """Read every scalar as a string, including hex, booleans and null."""
    text = Path(path).read_text(encoding="utf-8")
    values = yaml.load(text, Loader=yaml.BaseLoader)
    if values is None:
        return {}
    if not isinstance(values, dict):
        raise TypeError("the YAML root must be a mapping")
    return values


def scalar_text(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def merge_text(defaults, supplied, path="config"):
    """Check field names/structure, but never parse or validate scalar values."""
    if not isinstance(supplied, dict):
        raise TypeError(f"{path} must be a mapping")
    unknown = supplied.keys() - defaults.keys()
    if unknown:
        raise ValueError(f"unknown {path} fields: {unknown}")
    result = {}
    for key, default in defaults.items():
        value = supplied.get(key, default)
        if isinstance(default, dict):
            result[key] = merge_text(default, value, f"{path}.{key}")
        elif isinstance(value, (dict, list)):
            raise TypeError(f"{path}.{key} must be a scalar")
        else:
            result[key] = scalar_text(value)
    return result


def typed_values(texts, defaults, path="config"):
    """Convert a form snapshot according to the Config schema at the action boundary."""
    values = {}
    for key, default in defaults.items():
        text = texts[key]
        name = f"{path}.{key}"
        if isinstance(default, dict):
            values[key] = typed_values(text, default, name)
            continue
        text = text.strip()
        try:
            if isinstance(default, bool):
                value = yaml.safe_load(text)
                if type(value) is not bool:
                    raise ValueError("expected a boolean")
            elif default is None:
                value = None if text.lower() in ("", "null", "~") else parse_integer(text)
            elif isinstance(default, int):
                value = parse_integer(text)
            else:
                value = text
        except (ValueError, yaml.YAMLError) as error:
            raise ValueError(f"{name}: {error}") from error
        values[key] = value
    return values


def preserve_integer_literals(mapping, source):
    """Keep valid YAML integer spellings when serializing a validated Config."""
    for key, value in mapping.items():
        literal = source.get(key)
        if isinstance(value, dict) and isinstance(literal, dict):
            preserve_integer_literals(value, literal)
        elif type(value) is int and isinstance(literal, str):
            parsed = yaml.safe_load(literal)
            if type(parsed) is int and parsed == value:
                mapping[key] = IntegerLiteral(value, literal)
