"""D154–162 and D174. Use a declared order and preserve unresolved positions."""

from collections import defaultdict
from itertools import combinations

from ...sequence.readings import EXCLUDED, UNKNOWN
from ...sequence.rhythm import rhythm
from ...synthesis.replay import distinct_ids
from .readings import mapping, number


def _lost(runs, other):
    lost, unresolved = [], []
    for run in runs:
        inside = other[run["start"] - 1:run["end"]]
        if "absent" in inside:
            lost.append(run)
        elif any(s != "present" for s in inside):
            unresolved.append(run)
    return lost, unresolved


def positions(left, right, order):
    a, b = (rhythm(order, values, []) for values in (left, right))
    lost, unknown = _lost(b["runs"], left)
    gained, open_runs = _lost(a["runs"], right)
    closing = b["runs"][-1] if right and right[-1] == "present" else None
    return dict(candidate=a, reference=b, lost_runs=lost, unconfirmed_runs=unknown,
                new_runs=gained, unverified_new_runs=open_runs,
                closing_run_lost=(None if closing is None or closing in unknown else closing in lost),
                missed=[i for i, (x, y) in enumerate(zip(left, right), 1)
                        if x == "absent" and y == "present"],
                extra=[i for i, (x, y) in enumerate(zip(left, right), 1)
                       if x == "present" and y == "absent"],
                unresolved=[i for i, (x, y) in enumerate(zip(left, right), 1)
                            if x in UNKNOWN or y in UNKNOWN],
                excluded=[i for i, pair in enumerate(zip(left, right), 1) if EXCLUDED in pair],
                eligibility_disagreement=[i for i, pair in enumerate(zip(left, right), 1)
                                          if pair.count(EXCLUDED) == 1])


def _interval(item):
    if type(item) is int:
        return (item, item)
    if isinstance(item, list) and len(item) == 2:
        return tuple(map(number, item))
    raise ValueError("Expected a cut position or a supported interval")


def validate_cuts(cuts, size):
    if not isinstance(cuts, list):
        raise ValueError("List boundaries after one-based appearance positions")
    previous = 0
    for lo, hi in sorted(map(_interval, cuts)):
        if not previous < lo <= hi < size:
            raise ValueError("Use disjoint, in-range cuts in each reading or separate alternatives")
        previous = hi


def _match(left, right, tolerance):
    # Ordered, disjoint intervals. Optimize cardinality, then total absolute
    # displacement. A nearest-first greedy match can lose an entire boundary.
    def displacement(a, b):
        return max(0, a[0] - b[1]) + min(0, a[1] - b[0])

    m, n = len(left), len(right)
    best = [[(0, 0)] * (n + 1) for _ in range(m + 1)]
    move = {}
    for i, x in enumerate(left, 1):
        for j, y in enumerate(right, 1):
            options = [(best[i-1][j], "extra"), (best[i][j-1], "missed")]
            distance = abs(displacement(x, y))
            if distance <= tolerance:
                hits, cost = best[i-1][j-1]
                options.append(((hits + 1, cost - distance), "match"))
            best[i][j], move[i, j] = max(options, key=lambda pair: pair[0])
    pairs, extra, missed = [], [], []
    i, j = m, n
    while i or j:
        if not j or (i and move[i, j] == "extra"):
            i -= 1
            extra.append(list(left[i]))
        elif not i or move[i, j] == "missed":
            j -= 1
            missed.append(list(right[j]))
        else:
            i, j = i - 1, j - 1
            d = displacement(left[i], right[j])
            pairs.append(dict(candidate=list(left[i]), reference=list(right[j]),
                              displacement=d, intersects=d == 0))
    return dict(tolerance=tolerance, matches=pairs[::-1], missed=missed[::-1], extra=extra[::-1])


def boundaries(left, right, tolerance):
    a, b = (sorted(map(_interval, items)) for items in (left, right))
    points = [[x for x in items if x[0] == x[1]] for items in (a, b)]
    return dict(exact=_match(*points, 0),
                nonpoint_counts=[len(a) - len(points[0]), len(b) - len(points[1])],
                supported_intervals=_match(a, b, 0),
                relaxed=_match(a, b, tolerance) if tolerance is not None else None)


def validate_groups(groups, roster):
    mapping(groups)
    for members in groups.values():
        if members is not None and (not distinct_ids(members) <= roster or not members):
            raise ValueError("Group members must name roster appearances")


def _membership(groups):
    memberships = defaultdict(list)
    for name, members in groups.items():
        for member in members or []:
            memberships[member].append(name)
    return memberships


def _divided(source, other, shared):
    changes = {}
    for name, members in source.items():
        broken = [[x, y] for x, y in combinations(sorted(shared.intersection(members or [])), 2)
                  if set(other[x]).isdisjoint(other[y])]
        if broken:
            changes[name] = dict(separated_pairs=broken,
                                 across=sorted({k for pair in broken for m in pair for k in other[m]}))
    return changes


def groups(left, right, roster, complete):
    a, b = _membership(left), _membership(right)
    shared = a.keys() & b.keys()
    resolved = complete and None not in left.values() and None not in right.values()
    # A member in two themes alone is no evidence of a merger or a split.
    def profile(data, index):
        return dict(overlap={k: v for k, v in index.items() if len(v) > 1},
                    singletons=sorted(k for k, v in data.items() if v and len(v) == 1),
                    unassigned=sorted(roster - index.keys()),
                    unresolved=sorted(k for k, v in data.items() if v is None))

    changes = {}
    for name in sorted(left.keys() & right.keys()):
        if left[name] is not None and right[name] is not None:
            changes[name] = dict(added=sorted(set(left[name]) - set(right[name])),
                                 missing=sorted(set(right[name]) - set(left[name])))
    return dict(candidate=profile(left, a), reference=profile(right, b),
                membership_changes=changes, jointly_assigned=sorted(shared),
                missed_groups=sorted(right.keys() - left.keys()),
                extra_groups=sorted(left.keys() - right.keys()),
                splits=_divided(right, a, shared) if resolved else None,
                merges=_divided(left, b, shared) if resolved else None)
