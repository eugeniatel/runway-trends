"""Conservative D44/D64 ranges for named seasons and groups of seasons."""

from fractions import Fraction

from ...compare.contract import _limits
from ...measurement.counts import _summary


def _check_members(cell):
    # A number of slots or appearances is not necessarily a count of units.
    for report in cell["reports"].values():
        members, counts = report["members"], report["counts"]
        computed = _summary(members, counts["scope"], counts["feature"])
        for field in ("eligible", "present", "absent", "unresolved", "not_applicable",
                      "not_examined", "not_observable", "conflicting", "indeterminate"):
            if type(counts[field]) is not int or counts[field] != computed[field]:
                raise ValueError("Historical counts disagree with the measured units")


class Season:
    """Cache exact endpoints. Never infer a missing season from its neighbors."""

    def __init__(self, cell):
        from ..contract import describe

        self.cell = cell
        self.year = cell["year"]
        if cell["status"] == "usable":
            _check_members(cell)
        self.description = describe(cell)
        self.bounds = self.presence = None
        if self.description["bounds_pct"] is not None:
            self.counts = [r["counts"] for r in cell["reports"].values()]
            limits = [_limits(c) for c in self.counts]
            self.bounds = min(a for a, b in limits), max(b for a, b in limits)
            # A house is represented at least once vs. share of all measured units.
            self.presence = (int(self.bounds[0] > 0), int(self.bounds[1] > 0))


def _percent(bounds):
    return None if bounds is None else [float(100 * value) for value in bounds]


def _mean(bounds):
    if not bounds or None in bounds:
        return None
    return tuple(Fraction(sum(side), len(bounds)) for side in zip(*bounds))


def _pooled(shows):
    """Keep the extreme numerators for each attainable joint denominator.

    Choices are local to each event. Coalescing equal denominators after each
    addition avoids enumerating the Cartesian product over the whole history.
    """
    if not shows or any(s.bounds is None for s in shows):
        return None
    totals = {0: (0, 0)}
    for show in shows:
        step = {}
        for n, (lo, hi) in totals.items():
            for c in show.counts:
                size = n + c["eligible"]
                low = lo + c["present"]
                high = hi + c["present"] + c["unresolved"]
                a, b = step.get(size, (low, high))
                step[size] = min(low, a), max(high, b)
        totals = step
    return (min(Fraction(a, n) for n, (a, b) in totals.items()),
            max(Fraction(b, n) for n, (a, b) in totals.items()))


def _shift(result):
    bounds = result["bounds_pp"]
    correction = None
    if result["direction"] in ("higher", "lower"):
        correction = -min(bounds, key=abs)
    return dict(result, offset_to_zero_pp=correction)


def _change(before, after):
    result = dict(earlier_pct=_percent(before), later_pct=_percent(after))
    if before is None or after is None:
        return _shift(dict(result, direction="withheld", bounds_pp=None, difference_pp=None))
    low, high = after[0] - before[1], after[1] - before[0]
    direction = ("higher" if low > 0 else "lower" if high < 0 else
                 "equal" if low == high == 0 else "unresolved")
    return _shift(dict(result, direction=direction, bounds_pp=_percent((low, high)),
                       difference_pp=float(low * 100) if low == high else None))


def window(past, last, *, omit_endpoint=False):
    endpoint = None if omit_endpoint else last.bounds
    return dict(baseline_years=[s.year for s in past], final_year=last.year,
                unavailable_years=[s.year for s in [*past, last] if s.bounds is None],
                equal_show=_change(_mean([s.bounds for s in past]), endpoint),
                pooled_units=_change(_pooled(past), endpoint))


def house_readings(shows):
    from ..contract import contrast

    past, last = shows[:-1], shows[-1]
    each = [dict(year=s.year, final_year=last.year,
                 **_shift(contrast(s.cell, last.cell))) for s in past]
    available = [s for s in past if s.bounds is not None]
    return dict(final_year=last.year, each_prior=each,
                windows=[window(past[i:], last) for i in range(len(past))],
                available_prior=window(available, last))


def _group_change(earlier, later, left, right):
    def summarize(key):
        before = _mean([getattr(earlier[h], key) for h in left])
        after = _mean([getattr(later[h], key) for h in right])
        return _change(before, after)

    return dict(earlier_houses=left, later_houses=right, mean_prevalence=summarize("bounds"),
                house_presence=summarize("presence"))


def panel_readings(series, *, omissions):
    """Change among available, paired and all-year common house sets."""
    periods = []
    for column in zip(*series.values()):
        rows = dict(zip(series, column))
        members = [h for h in rows if rows[h].bounds is not None]
        periods.append((column[0].year, rows, members))
    common = [h for h in series if all(s.bounds is not None for s in series[h])]
    final_year, late, right = periods[-1]
    comparisons = []
    for year, early, left in periods[:-1]:
        paired = [h for h in left if h in right]
        comparison = dict(year=year, final_year=final_year,
                          available=_group_change(early, late, left, right),
                          paired=_group_change(early, late, paired, paired),
                          balanced=_group_change(early, late, common, common))
        if omissions:
            omitted = comparison["omit_house"] = {}
            for house in paired:
                remaining = [h for h in paired if h != house]
                omitted[house] = _group_change(early, late, remaining, remaining)
        comparisons.append(comparison)
    return dict(balanced_houses=common, each_prior=comparisons,
                participation=[dict(year=y, available=group,
                                    unavailable=[h for h in rows if h not in group])
                               for y, rows, group in periods])
