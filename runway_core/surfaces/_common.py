"""Checks and arithmetic shared by the synthetic surface measurements."""

import math

from ..observations.storage import text


def require(condition, message):
    if not condition:
        raise ValueError(message)


def obj(row, required=(), optional=()):
    require(isinstance(row, dict) and set(required) <= row.keys()
            and row.keys() <= set(required) | set(optional), "Missing or unexpected fields")


def number(x, *, positive=False):
    require(type(x) in (float, int) and math.isfinite(x) and (not positive or x > 0),
            "Expected a finite number in range")
    return x


def flag(*values):
    require(all(type(x) is bool for x in values), "Expected boolean cues")


def array(values, size=None):
    require(isinstance(values, list) and (size is None or len(values) == size), "Invalid array")
    return values


def names(values):
    text(*array(values))
    require(len(values) == len(set(values)), "Duplicate identifiers")
    return set(values)


def point(value):
    x, y = array(value, 2)
    return number(x), number(y)


def ratio(n, d):
    return n / d if d else None


def interval(confirmed, unresolved, total):
    require(all(type(x) is int and x >= 0 for x in (confirmed, unresolved, total))
            and confirmed + unresolved <= total, "Incoherent fixed-domain counts")
    return dict(confirmed=confirmed, unresolved=unresolved, total=total,
                lower=ratio(confirmed, total), upper=ratio(confirmed + unresolved, total))


def diversity(counts):
    """D93, D110, D129. One declared depth. Exclude unresolved mass upstream."""
    require(isinstance(counts, dict), "Provide counts by category")
    text(*counts)
    require(all(number(n) >= 0 for n in counts.values()), "Negative weight")
    total = math.fsum(counts.values())
    p = [n / total for n in counts.values() if n]
    h = -math.fsum(x * math.log(x) for x in p) if p else None
    concentration = math.fsum(x*x for x in p) if p else None
    return dict(richness=len(p), mass=total, entropy=h, concentration=concentration,
                effective_shannon=math.exp(h) if p else None, largest=max(p, default=None),
                inverse_simpson=ratio(1, concentration))
