"""Exact rates on a named set of comparable, nonempty house populations."""

from fractions import Fraction


def _pooled(groups, side, choose):
    """Optimize the ratio of sums over one local scenario per house.

    Each option is (present, present + unresolved, eligible). At ratio r,
    choosing the extreme of P - r*N separately in each house optimizes
    that difference for the whole group. All N are positive. A zero sum
    proves optimality. Otherwise the new feasible ratio strictly improves
    after the first step, and only finitely many ratios are possible.
    """
    if all(len(group) == 1 for group in groups):
        return Fraction(sum(group[0][side] for group in groups), sum(group[0][2] for group in groups))
    ratio = Fraction(0)
    while True:
        def score(option):
            return option[side] * ratio.denominator - option[2] * ratio.numerator

        rows = [choose(options, key=score) for options in groups]
        result = Fraction(sum(v[side] for v in rows), sum(v[2] for v in rows))
        if result == ratio:
            return result
        ratio = result


def _rates(groups, looks):
    equal, pooled = [], []
    for side, choose in enumerate((min, max)):
        rates = [choose(Fraction(v[side], v[2]) for v in options) for options in groups]
        equal.append(sum(rates) / len(groups))
        if looks:
            pooled.append(_pooled(groups, side, choose))
    return {"equal_house": equal, "pooled_looks": pooled or None}


def _pct(bounds):
    return [float(100 * value) for value in bounds] if bounds else None


def _option(counts):
    p = counts["present"]
    return p, p + counts["unresolved"], counts["eligible"]


def _summary(cells, *, show_weights=False):
    """Use only cells with rates defined under every submitted assignment."""
    unit = cells[0]["unit"] if cells else None
    empty = {"equal_house": None, "pooled_looks": None}
    if not cells:
        output = dict(unit=None, selected_counts=None, **empty)
        if show_weights:
            output["selected_by_house"] = {}
        return output, empty

    selected = [c["reports"][c["scenario"]]["counts"] for c in cells]
    counts = {key: sum(row[key] for row in selected)
              for key in ("eligible", "present", "absent", "unresolved",
                          "not_examined", "not_applicable")}
    groups = [[_option(r["counts"]) for r in cell["reports"].values()] for cell in cells]
    rates = _rates(groups, unit == "appearance")
    chosen = (_rates([[_option(row)] for row in selected], unit == "appearance")
              if any(len(group) > 1 for group in groups) else rates)
    output = dict(unit=unit, selected_counts=counts)
    if show_weights:
        # The same annual total can conceal a complete reversal of weights.
        output["selected_by_house"] = {
            cell["house"]: dict(event_id=cell["event_id"], scenario=cell["scenario"],
                                **{key: row[key] for key in counts},
                                equal_weight_pct=100 / len(cells),
                                pooled_weight_pct=(100 * row["eligible"] / counts["eligible"]
                                                   if unit == "appearance" else None))
            for cell, row in zip(cells, selected)}
    for name, bounds in rates.items():
        output[name] = (dict(bounds_pct=_pct(bounds), selected_bounds_pct=_pct(chosen[name]))
                        if bounds else None)
    return output, rates


def _change(before, after):
    if not before or not after:
        return dict(direction="withheld", bounds_pp=None, difference_pp=None)
    lo, hi = after[0] - before[1], after[1] - before[0]
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    return dict(direction=direction, bounds_pp=_pct([lo, hi]),
                difference_pp=float(100 * lo) if lo == hi else None)


def weighting(cells, *, show_weights=False):
    return _summary(cells, show_weights=show_weights)[0]


def matched_weighting(earlier, later):
    """Compare the same houses. Classify the difference before rounding."""
    first, left = _summary(earlier)
    last, right = _summary(later)
    changes = {name: _change(left[name], right[name]) for name in left}
    return dict(earlier=first, later=last, change=changes)
