"""Exploratory, per-dimension section comparisons. No chapter assignment."""

from fractions import Fraction
from itertools import combinations, groupby, product

from .readings import ABSENT, EXCLUDED, MISSING, PRESENT, RESOLVED
from .rhythm import counts


def _difference(left, right):
    def share(c):
        return Fraction(c["present"], c["present"] + c["absent"])
    if left["resolved_share"] is None or right["resolved_share"] is None:
        return None
    return share(right) - share(left)


def _comparison(states, split, start, stop):
    left, right = counts(states[start:split]), counts(states[split:stop])
    delta = _difference(left, right)
    # A positive change contrasts earlier negatives with later positives.
    # Ties and unsupported comparisons have no nominated direction.
    earlier = later = None
    exceptions = []
    if delta:
        a, b = (ABSENT, PRESENT) if delta > 0 else (PRESENT, ABSENT)
        earlier = max(i+1 for i in range(start, split) if states[i] == a)
        later = min(i+1 for i in range(split, stop) if states[i] == b)
        exceptions = [i+1 for i in range(start, stop) if states[i] == (b if i < split else a)]
    limits = None
    if left["eligible"] and right["eligible"]:
        limits = [right["minimum"] - left["maximum"], right["maximum"] - left["minimum"]]
    return dict(split_after=split, extent=[start+1, stop], left=left, right=right,
                eligible_shift_limits=limits,
                resolved_shift=float(delta) if delta is not None else None,
                last_earlier=earlier, first_later=later, exceptions=exceptions), delta


def sections(states, widths):
    """All one-split alternatives. Compare full flanks and equal local windows."""
    scans = []
    n = len(states)
    for width in [None] + widths:
        candidates, leaders, largest = [], [], Fraction(0)
        for split in range(1, n):
            if width is None:
                start, stop = 0, n
            elif width <= split <= n-width:
                start, stop = split-width, split+width
            else:
                continue
            row, delta = _comparison(states, split, start, stop)
            candidates.append(row)
            if delta and abs(delta) >= largest:
                if abs(delta) > largest:
                    leaders = []
                largest = abs(delta)
                leaders.append(split)
        scans.append(dict(width=width, comparisons=candidates, strongest=leaders,
                          comparable=sum(c["resolved_shift"] is not None for c in candidates)))
    switches, isolated, alternating = [], [], []
    for i in range(1, n):
        a, b = states[i-1:i+1]
        if a not in RESOLVED or b not in RESOLVED or a == b:
            continue
        sustained = i >= 2 and i+1 < n and states[i-2] == a and states[i+1] == b
        switches.append(dict(after=i, earlier=a, later=b, persists_on_both_sides=sustained))
        if i+1 < n and states[i+1] == a:
            isolated.append(i+1)
    for _, group in groupby(enumerate(switches), lambda p: p[1]["after"] - p[0]):
        chain = [switch["after"] for _, switch in group]
        # ABAB contains two distinct switches back and forth beyond a single ABA departure.
        if len(chain) >= 3:
            alternating.append([chain[0], chain[-1]+1])
    return dict(undivided=counts(states), scans=scans, adjacent_changes=switches,
                one_position_departures=isolated, alternating_spans=alternating)


def compare_dimensions(features, table):
    """Offsets for unambiguous single changes and variation at each observed return."""
    offsets, returns = [], []
    singles = {}
    for key, info in features.items():
        switches = info["sections"]["adjacent_changes"]
        if len(switches) == 1 and all(state in RESOLVED for state in table[key]):
            singles[key] = switches[0]["after"]
        for gap in info["returns"]:
            start, end = gap["start"], gap["end"]
            retained, changes, unresolved = [], [], []
            for alias, column in table.items():
                x, y = column[start-1], column[end-1]
                if x not in RESOLVED or y not in RESOLVED:
                    unresolved.append(alias)
                elif x != y:
                    changes.append(dict(question=alias, earlier=x, later=y))
                elif x == PRESENT:
                    retained.append(alias)
            returns.append(dict(question=key, start=start, end=end, retained=retained,
                                changes=changes, unresolved=unresolved))
    for a, b in combinations(singles, 2):
        offsets.append(dict(first=a, second=b, first_change_after=singles[a],
                            second_change_after=singles[b], signed_offset=singles[b]-singles[a]))
    return dict(single_change_offsets=offsets, return_comparisons=returns)


def _witnesses(measures, alias, look):
    case = measures[alias]["cases"][look]
    if case["status"] != PRESENT:
        return []
    return [s for s in case["slots"] if s["source"] == "adjudication"
            and not s["exclusion"] and s["trait_status"] == PRESENT]


def _compatible(a, b):
    if not a.get("subject_id") or a["subject_id"] != b.get("subject_id"):
        return False
    if a["state_id"] and b["state_id"] and a["state_id"] != b["state_id"]:
        return False
    for x, y in product(a["evidence"], b["evidence"]):
        if x["role"] != "support" or y["role"] != "support":
            continue
        if x["view_id"] == y["view_id"] or (x["state_id"] and x["state_id"] == y["state_id"]):
            return True
    return False


def overlap(a, b, positions, table, measures):
    """Same appearance is weaker than joint evidence in a shared view or state."""
    both, union, excluded, unresolved_intersection, unresolved_union = [], [], [], [], []
    joint = {}
    for i, (x, y) in enumerate(zip(table[a], table[b]), 1):
        if MISSING in (x, y) or EXCLUDED in (x, y):
            excluded.append(i)
            continue
        if PRESENT in (x, y):
            union.append(i)
        elif (x, y) != (ABSENT, ABSENT):
            unresolved_union.append(i)
        if x == y == PRESENT:
            both.append(i)
            look = positions[i-1]
            witnesses = [[s["slot_id"], t["slot_id"]]
                         for s, t in product(_witnesses(measures, a, look), _witnesses(measures, b, look))
                         if _compatible(s, t)]
            if witnesses:
                joint[i] = witnesses
        elif ABSENT not in (x, y):
            unresolved_intersection.append(i)
    bridges = []
    for _, block in groupby(enumerate(both), lambda p: p[1] - p[0]):
        inside = [i for _, i in block]
        left, right = inside[0]-1, inside[-1]+1
        if not left or right > len(positions) or not all(i in joint for i in inside):
            continue
        for earlier, later in ((a, b), (b, a)):
            if (table[earlier][left-1], table[later][left-1], table[earlier][right-1],
                    table[later][right-1]) != (PRESENT, ABSENT, ABSENT, PRESENT):
                continue
            l, r = positions[left-1], positions[right-1]
            if any(measures[key]["cases"][look]["status"] != table[key][i-1]
                   for key in (a, b) for i, look in ((left, l), (right, r))):
                continue
            bridges.append(dict(earlier=earlier, later=later, before=l, after=r,
                                positions=inside, appearances=[positions[i-1] for i in inside],
                                earlier_slots=[s["slot_id"] for s in _witnesses(measures, earlier, l)],
                                later_slots=[s["slot_id"] for s in _witnesses(measures, later, r)],
                                joint_slots=[joint[i] for i in inside]))
    return dict(themes=[a, b], eligible=len(positions)-len(excluded), excluded_or_missing=excluded,
                union=union, intersection=both, unresolved_union=unresolved_union,
                unresolved_intersection=unresolved_intersection, shared_view_or_state=list(joint),
                bridge_candidates=bridges)


def _sensitivity(rows):
    """Compare per-span split candidates by both position and appearance pair."""
    available = [row for row in rows if row["comparable"]]
    common = None
    for row in available:
        current = {tuple(pair) for pair in row["edges"] if None not in pair}
        common = current if common is None else common & current
    same = None
    if len(available) >= 2:
        same = all(row["candidates"] == available[0]["candidates"] for row in available[1:])
    return dict(comparisons=rows, comparable=len(available), unavailable=len(rows)-len(available),
                shared_strongest_edges=sorted(map(list, common or [])), same_candidates=same)


def stability(scenarios, aliases):
    """Only compare whole single spans. Never let a fragment stand in for a show."""
    metrics, boundaries = {}, {k: [] for k in aliases}
    omitted = []
    for record in scenarios:
        name = record["name"]
        if len(record["spans"]) != 1 or record["positions"] != record["spans"][0]["positions"]:
            omitted.append(name)
            continue
        span = record["spans"][0]
        positions = span["positions"]
        features = {}
        for key, data in span["features"].items():
            features[key] = dict(present=data["counts"]["present"], eligible=data["counts"]["eligible"],
                                 unresolved=data["counts"]["unresolved"],
                                 missing_positions=data["counts"]["missing_positions"],
                                 run_lengths=[r["length"] for r in data["runs"]],
                                 returns=[[g["earlier"], g["later"]] for g in data["returns"]])
            for scan in data["sections"]["scans"]:
                leaders = set(scan["strongest"])
                candidates = [dict(split_after=row["split_after"],
                                   direction="increase" if row["resolved_shift"] > 0 else "decrease",
                                   anchors=[positions[row["last_earlier"]-1], positions[row["first_later"]-1]])
                              for row in scan["comparisons"] if row["split_after"] in leaders]
                boundaries[key].append(dict(name=name, width=scan["width"], comparable=scan["comparable"],
                                            candidates=candidates, splits=scan["strongest"], edges=[
                                                positions[i-1:i+1] for i in scan["strongest"]]))
        metrics[name] = dict(
            features=features,
            transitions=[[t["source"], t["destination"], t["lag"], t["count"],
                          t["eligible"], t["conditional"]] for t in span["transitions"]],
            overlap=[dict(themes=o["themes"], intersection=[positions[i-1] for i in o["intersection"]],
                          union=[positions[i-1] for i in o["union"]]) for o in span["overlaps"]],
            bridges=[[b["earlier"], b["later"], b["appearances"]] for o in span["overlaps"]
                     for b in o["bridge_candidates"]],
            progression={k: v["direction"] for k, v in span["progressions"].items()})
    invariant, changed, uncertain = [], [], []
    if len(metrics) >= 2:
        def incomplete(c):
            return c["unresolved"] or c["missing_positions"] or not c["eligible"]

        first = next(iter(metrics.values()))
        for key in aliases:
            columns = [m["features"][key] for m in metrics.values()]
            for item in columns[0]:
                if any(c[item] != columns[0][item] for c in columns):
                    changed.append([key, item])
                elif any(incomplete(c) for c in columns):
                    uncertain.append([key, item])
                else:
                    invariant.append([key, item])
        for field in ("transitions", "overlap", "bridges", "progression"):
            if any(m[field] != first[field] for m in metrics.values()):
                changed.append([field])
            elif not first[field]:
                continue
            elif (field == "progression" and None in first[field].values()
                  or field == "transitions" and any(t[3] is None for t in first[field])
                  or field in ("overlap", "bridges") and any(
                      incomplete(c) for m in metrics.values() for c in m["features"].values())):
                uncertain.append([field])
            else:
                invariant.append([field])
    return dict(invariant=invariant, changed=changed, uncertain=uncertain, examined=metrics, omitted=omitted,
                boundaries={k: _sensitivity(rows) for k, rows in boundaries.items()})
