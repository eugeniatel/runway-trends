"""D44/D64 classification limits for two fixed eligible populations."""

from fractions import Fraction


def _limits(counts):
    if not isinstance(counts, dict):
        raise ValueError("Expected a count ledger")
    if counts.get("withheld_reason"):
        return None
    n, p, u = (counts.get(k) for k in ("eligible", "present", "unresolved"))
    if any(type(x) is not int or x < 0 for x in (n, p, u)) or p + u > n:
        raise ValueError("Expected nonnegative counts within the eligible population")
    if "absent" in counts and (type(counts["absent"]) is not int or counts["absent"] != n - p - u):
        raise ValueError("Inconsistent eligible population")
    if not n:
        return None
    return Fraction(p, n), Fraction(p + u, n)


def contrast(left_counts, right_counts):
    """Right minus left in percentage points. Classify before rounding.

    Each supported ledger has present, eligible and unresolved counts. Empty
    populations and withheld estimates have no direction or numeric bounds.
    These limits concern classification within the two selected populations.
    They do not model omitted looks, measurement error or sampling.
    """
    left, right = _limits(left_counts), _limits(right_counts)
    if left is None or right is None:
        return dict(difference_pp=None, bounds_pp=None, direction="withheld")
    lo = 100 * (right[0] - left[1])
    hi = 100 * (right[1] - left[0])
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    return dict(difference_pp=float(lo) if lo == hi else None,
                bounds_pp=[float(lo), float(hi)], direction=direction)


def outer_limits(cases):
    """Combine marginal or joint contrasts without discarding unavailable pairs."""
    contrasts = [c["contrast"] for c in cases]
    if not contrasts or any(c["bounds_pp"] is None for c in contrasts):
        return dict(difference_pp=None, bounds_pp=None, direction="withheld")
    low = min(c["bounds_pp"][0] for c in contrasts)
    high = max(c["bounds_pp"][1] for c in contrasts)
    directions = {c["direction"] for c in contrasts}
    direction = directions.pop() if len(directions) == 1 else "unresolved"
    return dict(difference_pp=low if low == high else None, bounds_pp=[low, high],
                direction=direction)
