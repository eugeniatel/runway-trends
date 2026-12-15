"""Strict JSON contracts for unreviewed foreground observations and analytical choices."""

import re

from ..observations.storage import text
from ..visual.adapters import digest, fields

_SHA = re.compile("[0-9a-f]{64}")
CODES = ("1", "0", "?", "x", "u")


def _list(value, label, *, minimum=0, maximum=None):
    if (not isinstance(value, list) or len(value) < minimum
            or (maximum is not None and len(value) > maximum)):
        raise ValueError("Invalid list for " + label)
    return value


def _names(value, label, minimum=0):
    _list(value, label, minimum=minimum)
    text(*value)
    if len(set(value)) != len(value):
        raise ValueError("Duplicate name in " + label)
    return value


def _positive(value, label, maximum=None):
    if type(value) is not int or value < 1 or (maximum is not None and value > maximum):
        raise ValueError("Invalid positive integer for " + label)


def _mapping(value, label):
    if not isinstance(value, dict):
        raise ValueError("Expected a named mapping for " + label)
    text(*value)
    return value


def _row(raw, number, keys, seen):
    fields(raw, {"number", "tests", "lower", "sha256", "source"}, {"conflicts", "regions"})
    _positive(raw["number"], "number")
    if raw["number"] != number:
        raise ValueError("Preserve every published position in order, starting at 1")
    sha = raw["sha256"]
    text(sha, raw["source"], raw["lower"])
    if not _SHA.fullmatch(sha) or sha in seen:
        raise ValueError("Missing, invalid or repeated image SHA-256")
    seen.add(sha)
    tests = raw["tests"]
    fields(tests, keys)
    if any(code not in CODES for code in tests.values()):
        raise ValueError("Unknown visual state")
    disagreements = _names(raw.get("conflicts", []), "conflicts")
    if not set(disagreements) <= keys:
        raise ValueError("Unknown disputed feature")
    regions = _mapping(raw.get("regions", {}), "regions")
    for key, places in regions.items():
        if tests.get(key) != "1":
            raise ValueError("Region requires a supported visible feature")
        _names(places, "regions", 1)
    return dict(number=number, lower=raw["lower"], tests=dict(tests),
                conflicts=sorted(disagreements), regions={k: sorted(v) for k, v in regions.items()})


def normalize(raw):
    """Keep source locators out of the calculations. Return data and a position index."""
    fields(raw, {"version", "features", "galleries"}, {"definitions"})
    if type(raw["version"]) is not int or raw["version"] != 1:
        raise ValueError("Expected gallery input version 1")
    features = _names(raw["features"], "features", 2)
    if any("+" in f for f in features):
        raise ValueError("Feature names cannot include +")
    keys = set(features)
    if "definitions" in raw:
        fields(raw["definitions"], keys)
        text(*raw["definitions"].values())
    seen = set()
    galleries, evidence = [], {}
    for g in _list(raw["galleries"], "galleries", minimum=1, maximum=2):
        fields(g, {"id", "rows"})
        name = g["id"]
        text(name)
        if name in evidence:
            raise ValueError("Duplicate gallery identifier")
        records = _list(g["rows"], "rows", minimum=1)
        rows = [_row(x, i, keys, seen) for i, x in enumerate(records, 1)]
        galleries.append(dict(id=name, rows=rows))
        evidence[name] = [{k: x[k] for k in ("number", "source", "sha256")} for x in records]
    # Bind a standalone evaluation to the definitions and source identities too.
    return dict(features=list(features), galleries=galleries, input_sha256=digest(raw)), evidence


def _positions(scenarios, sizes, *, intervals=False):
    for name, groups in _mapping(scenarios, "position groups").items():
        if name not in sizes:
            raise ValueError("Unknown gallery in plan")
        seen = set()
        for group in _list(groups, "position groups"):
            _list(group, "positions", minimum=2, maximum=2 if intervals else None)
            for pos in group:
                _positive(pos, "position", sizes[name])
            if intervals:
                if group[0] > group[1] or tuple(group) in seen:
                    raise ValueError("Reversed or duplicate interval")
                seen.add(tuple(group))
            else:
                if len(set(group)) != len(group) or seen.intersection(group):
                    raise ValueError("Duplicate family assignment within one scenario")
                seen.update(group)


def normalize_plan(plan, data):
    """Plan pair order is directional. Group overlap is allowed across scenarios only."""
    fields(plan, set(), {"pairs", "families", "subset", "windows", "intervals", "limit"})
    result = dict(pairs=[], families={}, subset="skirt/dress", windows=[3, 5], intervals={}, limit=10)
    result.update(plan)
    sizes = {g["id"]: len(g["rows"]) for g in data["galleries"]}
    text(result["subset"])
    seen = set()
    for pair in _list(result["pairs"], "pairs"):
        _list(pair, "pair", minimum=2, maximum=2)
        text(*pair)
        if (pair[0] == pair[1] or tuple(pair) in seen
                or not set(pair) <= set(data["features"])):
            raise ValueError("Expected unique directed pairs of distinct known features")
        seen.add(tuple(pair))
    for scenario in _mapping(result["families"], "families").values():
        _positions(scenario, sizes)
    _positions(result["intervals"], sizes, intervals=True)
    widths = _list(result["windows"], "windows", minimum=1)
    for width in widths:
        _positive(width, "window width")
    if len(set(widths)) != len(widths):
        raise ValueError("Duplicate window width")
    _positive(result["limit"], "limit")
    return result
