"""D44 and D64 for a named season and for changes between two seasons.

Only use cells assembled from verified measurement reports. Scenario names
are local. Gaps, unusable measurements and unknown classifications differ.
"""

from ..compare.contract import _limits


def _counts(cell):
    if cell["status"] in ("missing", "blocked"):
        return {}
    if cell["status"] != "usable" or cell["scenario"] not in cell["reports"]:
        raise ValueError("Expected a selected report for a usable season")
    result = {}
    for name, report in sorted(cell["reports"].items()):
        counts = report["counts"]
        if report.get("withheld_reason"):
            counts = dict(counts, withheld_reason=report["withheld_reason"])
        result[name] = counts
    return result


def _range(ledgers):
    limits = [_limits(c) for c in ledgers.values()]
    if not limits or None in limits:
        return None
    return min(v[0] for v in limits), max(v[1] for v in limits)


def describe(cell):
    """Presence requires a witness under every assignment, absence a complete negative."""
    ledgers = _counts(cell)
    limits = _range(ledgers)
    bounds, presence = None, "withheld"
    if limits is not None:
        lo, hi = limits
        bounds = [float(100 * lo), float(100 * hi)]
        presence = "present" if lo > 0 else "absent" if hi == 0 else "unresolved"
    return dict(status=cell["status"], presence=presence, bounds_pct=bounds,
                selected=ledgers.get(cell.get("scenario")))


def contrast(earlier, later):
    """Later minus earlier in percentage points across all submitted assignments."""
    # Independent choices across events let us subtract the outer endpoints
    # directly. Decide equality before converting either endpoint to a float.
    a, b = _range(_counts(earlier)), _range(_counts(later))
    if a is None or b is None:
        return dict(direction="withheld", bounds_pp=None, difference_pp=None)
    lo, hi = 100 * (b[0] - a[1]), 100 * (b[1] - a[0])
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    return dict(direction=direction, bounds_pp=[float(lo), float(hi)],
                difference_pp=float(lo) if lo == hi else None)
