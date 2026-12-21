"""Convert textual input into values for console actions and rule editing."""

import json
from enum import Enum
from inspect import Parameter
from types import UnionType
from typing import Any, Union, get_args, get_origin


def parameter_type(parameter: Parameter, *, fallback=str):
    """Use an explicit annotation, then an informative default, then fallback."""
    if parameter.annotation is not Parameter.empty:
        return parameter.annotation
    if parameter.default is not Parameter.empty and parameter.default is not None:
        return type(parameter.default)
    return fallback


def _invalid_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def parse_value(raw: str, annotation: Any, *, enum_as_value: bool = False):
    """Parse text without evaluating code. Enum values can be returned for JSON."""
    if not isinstance(raw, str):
        raise TypeError("Expected text input")

    if get_origin(annotation) in (Union, UnionType):
        # Prefer specific types over a catch-all string, regardless of union order.
        types = get_args(annotation)
        types = sorted(types, key=lambda t: 0 if t is type(None) else 2 if t in (str, Any, Parameter.empty) else 1)
        for part in types:
            try:
                return parse_value(raw, part, enum_as_value=enum_as_value)
            except (TypeError, ValueError):
                continue
        raise ValueError(f"Expected a value compatible with {annotation}")

    if annotation is type(None):
        if raw.strip().lower() in ("null", "none"):
            return None
        raise ValueError("Expected null or None")

    if isinstance(annotation, type) and issubclass(annotation, Enum):
        # Match the underlying value first, then allow an explicit member name.
        for member in annotation:
            try:
                value = parse_value(raw, type(member.value))
                if value == member.value:
                    return member.value if enum_as_value else member
            except (TypeError, ValueError):
                continue
        if raw in annotation.__members__:
            member = annotation[raw]
            return member.value if enum_as_value else member
        raise ValueError(f"Expected one of {[m.value for m in annotation]}")

    if annotation is str:
        return raw
    if annotation is bool:
        normalized = raw.strip().lower()
        if normalized in ("true", "yes", "y", "1", "on"):
            return True
        if normalized in ("false", "no", "n", "0", "off"):
            return False
        raise ValueError("Expected true or false")
    if annotation is int:
        return int(raw)
    if annotation is float:
        value = float(raw)
        json.dumps(value, allow_nan=False)
        return value
    if annotation in (dict, list, Any, Parameter.empty):
        value = json.loads(raw, parse_constant=_invalid_constant)
        # Also rejects numbers which overflowed to infinity during JSON parsing.
        json.dumps(value, allow_nan=False)
        if annotation in (dict, list) and not isinstance(value, annotation):
            raise ValueError(f"Expected {annotation.__name__}")
        return value
    raise TypeError(f"Unsupported argument type: {annotation}")


def parse_argument(raw: str, parameter: Parameter):
    """Parse a keyboard argument using its action parameter definition."""
    return parse_value(raw, parameter_type(parameter))
