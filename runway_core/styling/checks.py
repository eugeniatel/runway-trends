"""Small input checks shared by the cue tests and projected measurements."""

import math

from ..observations.storage import text


def number(value):
    try:
        if type(value) in (int, float) and math.isfinite(value):
            return value
    except OverflowError:
        pass
    raise ValueError("Expected a finite number")


def positive(value):
    if number(value) <= 0:
        raise ValueError("Expected a positive measurement")
    return value


def nonnegative(value):
    if number(value) < 0:
        raise ValueError("Expected a nonnegative measurement")
    return value


def names(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Expected a nonempty list of names")
    text(*value)
    if len(set(value)) != len(value):
        raise ValueError("Duplicate identifiers")
    return value


def fields(data, required, optional=()):
    if not isinstance(data, dict) or set(required) - data.keys() or data.keys() - set(required) - set(optional):
        raise ValueError(f"Expected {required}, optional {optional}")


def check(value, spec):
    if spec is bool:
        if type(value) is not bool:
            raise ValueError("Expected a boolean")
    elif isinstance(spec, str):
        if value not in spec.split():
            raise ValueError(f"Expected one of {spec}")
    else:
        spec(value)
