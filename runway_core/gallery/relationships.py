"""Directed co-presence questions on unreviewed positions (D44, D135, D148–152).

Each gallery is its own population. A pair asks how often the second cue
occurs with and without the first. Fixed groups use the known first states.
The attainable ranges also vary unresolved first states, using each position
once in each completion of the table. These are descriptive proportions.
"""

from fractions import Fraction

from .common import joint, locations, state


_CELLS = {("1", "1"): "both", ("1", "0"): "first_only",
          ("0", "1"): "second_only", ("0", "0"): "neither"}


def _ratio(p, n):
    return p / n if n else None


def _counts(n, p, a):
    resolved = p + a
    return dict(eligible=n, present=p, absent=a, unresolved=n - resolved,
                resolved=resolved, coverage=_ratio(resolved, n),
                minimum=_ratio(p, n), maximum=_ratio(n - a, n),
                resolved_share=_ratio(p, resolved))


def _readings(rows, feature):
    raw = [row["tests"][feature] for row in rows]
    if any(code not in ("1", "0", "?", "x", "u") for code in raw):
        raise ValueError("Unknown gallery reading for " + feature)
    codes = [state(row, feature) for row in rows]
    return dict(_counts(len(rows), codes.count("1"), codes.count("0")),
                observable=len(rows) - raw.count("x") - raw.count("u"),
                unexamined=raw.count("u"), insufficient=raw.count("x"),
                competing=raw.count("?"),
                disputed=sum(feature in row["conflicts"] for row in rows))


def _positive_limits(fixed, optional, k):
    """Fewest and most second cues in a group taking k optional positions."""
    n = optional["eligible"]
    low = fixed["present"] + max(0, k - (n - optional["present"]))
    high = fixed["eligible"] - fixed["absent"] + min(k, n - optional["absent"])
    return low, high


def _difference(both, first_only, second_only, neither):
    yes, no = both + first_only, second_only + neither
    if yes and no:
        return Fraction(both, yes) - Fraction(second_only, no)
    return None


def _endpoints(yes, no, optional):
    """Two attainable tables per split, linear in the number of unknown first states.

    For the upper difference, give the first group the k optional positions
    ordered by second present, unresolved, absent. The other group receives
    the rest. Resolve open seconds positively in the first group, negatively
    in the other. This simultaneously maximizes one rate and minimizes the
    other at those denominators. Reverse both choices for the lower bound.
    """
    count = optional["eligible"]
    for k in range(count + 1):
        m, n = yes["eligible"] + k, no["eligible"] + count - k
        low_yes, high_yes = _positive_limits(yes, optional, k)
        low_no, high_no = _positive_limits(no, optional, count - k)
        for p, q in ((low_yes, high_no), (high_yes, low_no)):
            cells = dict(both=p, first_only=m - p, second_only=q, neither=n - q)
            yield dict(given_present=Fraction(p, m) if m else None,
                       given_absent=Fraction(q, n) if n else None,
                       difference=_difference(**cells), cells=cells)


def _bounds(tables, name):
    defined = [table for table in tables if table[name] is not None]
    low = min(defined, key=lambda t: t[name], default=None)
    high = max(defined, key=lambda t: t[name], default=None)
    result = dict(minimum=float(low[name]) if low else None,
                  maximum=float(high[name]) if high else None,
                  undefined_possible=len(defined) < len(tables))
    if name == "difference":
        result.update(minimum_cells=low["cells"] if low else None,
                      maximum_cells=high["cells"] if high else None)
    return result


def _conditional(rows, first, second, cells):
    groups = {"1": [], "0": [], "?": []}
    for row in rows:
        code = state(row, first)
        groups[code if code in ("1", "0") else "?"].append(row)
    yes, no, optional = (_readings(groups[code], second) for code in ("1", "0", "?"))
    tables = list(_endpoints(yes, no, optional))
    resolved = _difference(**cells)
    return dict(given_present=yes, given_absent=no, given_unknown=optional,
                conditioning_unknown=optional["eligible"],
                resolved_difference=float(resolved) if resolved is not None else None,
                attainable={name: _bounds(tables, name)
                            for name in ("given_present", "given_absent", "difference")})


def _regional(both, first, second, n, absent):
    """Only a listed, shared location witnesses regional co-presence.

    Location lists give positive evidence only. As in reviewed co-occurrence,
    a whole view or an unspecified location cannot supply a regional match.
    """
    shared, disjoint, missing, by_region = [], [], [], {}
    for row in both:
        number = row["number"]
        a, b = locations(row, first), locations(row, second)
        if not a or not b:
            missing.append(number)
        elif a.isdisjoint(b):
            disjoint.append(number)
        else:
            shared.append(number)
            for name in sorted(a & b):
                by_region.setdefault(name, []).append(number)
    localized = len(shared) + len(disjoint)
    return dict(joint=_counts(n, len(shared), absent),
                among_both=_counts(len(both), len(shared), 0),
                localized_both=localized, shared_label_share=_ratio(len(shared), localized),
                shared=shared, by_region=by_region, disjoint_labels=disjoint,
                missing_locations=missing)


def _pair(rows, first, second):
    evidence = {name: [] for name in _CELLS.values()}
    unclassified, negatives, unknown, both = [], [], [], []
    observable = 0
    for row in rows:
        number = row["number"]
        if all(row["tests"][f] not in ("x", "u") for f in (first, second)):
            observable += 1
        cell = _CELLS.get((state(row, first), state(row, second)))
        together = joint(row, (first, second))
        if cell:
            evidence[cell].append(number)
        else:
            unclassified.append(dict(number=number, first=row["tests"][first],
                                     second=row["tests"][second], joint=together,
                                     conflicts=[f for f in (first, second) if f in row["conflicts"]]))
        if together == "1":
            both.append(row)
        elif together == "0":
            negatives.append(number)
        else:
            unknown.append(number)
    n = len(rows)
    cells = {name: len(numbers) for name, numbers in evidence.items()}
    classified = n - len(unclassified)
    constant = [f for f, sole in ((first, "first_only"), (second, "second_only"))
                if classified and cells["both"] + cells[sole] in (0, classified)]
    return dict(first=first, second=second, cells=cells, classified=classified,
                both_observable=observable, constant_among_classified=constant,
                cell_unresolved=len(unclassified), cell_coverage=_ratio(classified, n),
                marginals=dict(first=_readings(rows, first), second=_readings(rows, second)),
                joint=_counts(n, len(both), len(negatives)),
                joint_share=None if unknown else _ratio(len(both), n),
                second_given_first=_conditional(rows, first, second, cells),
                regional=_regional(both, first, second, n, len(negatives)),
                evidence=dict(cells=evidence, unclassified=unclassified,
                              joint_absent=negatives, joint_unresolved=unknown))


def analyze(data, plan):
    """Analyze normalized gallery data and preserve declared gallery and pair order."""
    try:
        pairs = plan["pairs"]
        features = set(data["features"])
        seen = set()
        for pair in pairs:
            if (not isinstance(pair, list) or len(pair) != 2 or pair[0] == pair[1]
                    or not set(pair) <= features or tuple(pair) in seen):
                raise ValueError("Expected unique ordered pairs of distinct gallery features")
            seen.add(tuple(pair))
        galleries = []
        for gallery in data["galleries"]:
            rows = gallery["rows"]
            if not rows or any(type(row["number"]) is not int or row["number"] != i
                               for i, row in enumerate(rows, 1)):
                raise ValueError("Expected every numbered gallery position in order")
            results = [_pair(rows, first, second) for first, second in pairs]
            galleries.append(dict(id=gallery["id"], positions=len(rows), pairs=results))
        if len(galleries) not in (1, 2) or len({g["id"] for g in galleries}) != len(galleries):
            raise ValueError("Expected one or two distinct galleries")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError("Incomplete gallery relationship input") from exc
    return dict(
        status="unreviewed", unit="numbered foreground gallery position", galleries=galleries,
        method=dict(
            evidence="Numbers refer to the enclosing gallery. Unclassified rows retain original "
                     "codes. Disputes reopen the affected cue. Observation gaps can overlap disputes.",
            rates="Shares use a 0 to 1 scale. Fixed conditional groups use known first states. "
                  "The difference subtracts the rate without the first cue from the rate with it.",
            attainable="Each unresolved cue can vary once per position within a pair. Extrema use "
                       "defined assignments only. An empty group makes its rate undefined. "
                       "The endpoint tables are possible completions of the four cells.",
            regional="Shared label share uses positions with both cues localized. A whole view or "
                     "unspecified location cannot establish a match. Missing or disjoint labels "
                     "leave other locations open."),
        limitations=[
            "Zero means no visible cue in this view. A common location cannot establish a shared "
            "item or interaction. Co-presence alone cannot establish dependence.",
            "Bounds cover missing classifications only. Endpoints can require different assignments "
            "and intermediate values need not be attainable.",
        ])
