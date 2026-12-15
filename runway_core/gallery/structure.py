"""Exploratory structure in unreviewed, published gallery order (D153–D168).

Use only the pure sequence calculations. No gallery slot becomes a reviewed
appearance, order edge or measurement. Each series keeps a code per position.
Pairs have two readings: a conjunction at one position and a directed test
from its first member to its second at the next gallery position.
"""

from ..discovery.diversity import distribution
from ..sequence.readings import ABSENT, PRESENT, RESOLVED
from ..sequence.rhythm import counts, ratio, rhythm, transition
from ..sequence.structure import sections
from .common import joint, state


_STATES = {"0": ABSENT, "1": PRESENT, "?": "indeterminate",
           "x": "not_observable", "u": "not_examined"}


def _counts(c):
    return dict(n=c["eligible"], supported=c["present"], possible=c["present"] + c["unresolved"],
                no_cue=c["absent"], unresolved=c["unresolved"], coverage=c["coverage"],
                resolved_share=c["resolved_share"], minimum=c["minimum"], maximum=c["maximum"])


def _interval(item):
    return dict(interval=item["interval"], inside=_counts(item["inside"]),
                outside=_counts(item["outside"]),
                inside_minus_outside_limits=item["inside_minus_outside_limits"],
                fraction_of_supported=item["fraction_of_known_occurrences"])


def _thirds(n):
    # Nearest whole positions at one and two thirds. Empty bins stay explicit.
    cuts = [0, (n + 1) // 3, (2 * n + 1) // 3, n]
    return [range(a + 1, b + 1) for a, b in zip(cuts, cuts[1:])]


def _transition(a, b):
    result = transition("source", "destination", a, b, 1)
    return dict(after=[i for i, _ in result["hits"]],
                unresolved_after=[i for i, _ in result["unresolved"]],
                opportunities=result["eligible"], supported=result["supported_count"],
                count=result["count"], share=result["share"], known_starts=result["known_starts"],
                unresolved_starts=result["unresolved_starts"],
                resolved_destinations=result["resolved_destinations"],
                conditional=result["conditional"],
                conditional_among_resolved=result["conditional_among_resolved"])


def _transitions(states):
    inverse = {PRESENT: ABSENT, ABSENT: PRESENT}
    columns = {"0": [inverse.get(s, s) for s in states], "1": states}
    return {x + y: _transition(a, b) for x, a in columns.items() for y, b in columns.items()}


def _union(a, b):
    """Count a position once even if both named cues are present (D160)."""
    supported, unknown = [], []
    for i, pair in enumerate(zip(a, b), 1):
        if PRESENT in pair:
            supported.append(i)
        elif pair != (ABSENT, ABSENT):
            unknown.append(i)
    return dict(supported=len(supported), possible=len(supported) + len(unknown),
                supported_positions=supported, unresolved_positions=unknown)


def _leaders(scan):
    """All ties at maximum nonzero absolute resolved shift, preserving sign."""
    splits = set(scan["strongest"])
    return [(row["split_after"], "increase" if row["resolved_shift"] > 0 else "decrease")
            for row in scan["comparisons"] if row["split_after"] in splits]


def _by_direction(leaders):
    return {sign: [i for i, direction in leaders if sign == direction]
            for sign in ("increase", "decrease")}


def _reopen(row, states, families):
    """Which withdrawals could erase a strict direction at this fixed split?

    In the worst case the high side has only its supported positives and the
    low side has every possible positive. Removing evidence reopens its slot,
    leaving both window sizes unchanged. Compare shares by cross multiplication.
    """
    start, end = row["extent"]
    split = row["split_after"]
    left, right = range(start, split + 1), range(split + 1, end + 1)
    low, high = (left, right) if row["resolved_shift"] > 0 else (right, left)
    weights = {i: len(low) for i in high if states[i-1] == PRESENT}
    margin = sum(weights.values()) - sum(states[i-1] != ABSENT for i in low) * len(high)
    if margin <= 0:
        return None
    weights.update({i: len(high) for i in low if states[i-1] == ABSENT})
    sensitive = [i for i in sorted(weights) if weights[i] >= margin]
    groups = {name: [k for k, group in enumerate(members, 1)
                     if sum(weights.get(i, 0) for i in group) >= margin]
              for name, members in families.items()}
    return dict(positions=sensitive, family_numbers=groups)


def _candidate(row, states, families):
    start, end = row["extent"]
    split = row["split_after"]
    sensitive = _reopen(row, states, families)
    return dict(split_after=split, left=[start, split], right=[split + 1, end],
                left_counts=_counts(row["left"]), right_counts=_counts(row["right"]),
                resolved_shift=row["resolved_shift"], shift_limits=row["eligible_shift_limits"],
                last_earlier=row["last_earlier"], first_later=row["first_later"],
                exceptions=row["exceptions"],
                unresolved=[i for i in range(start, end + 1) if states[i-1] not in RESOLVED],
                direction_holds=sensitive is not None, direction_at_risk_if_reopened=sensitive)


def _boundaries(result, states, families, limit):
    scans, comparable = [], []
    for scan in result["scans"]:
        leaders = _leaders(scan)
        if scan["comparable"]:
            comparable.append(set(leaders))
        selected = set(scan["strongest"][:limit])
        passages = [_candidate(r, states, families) for r in scan["comparisons"]
                    if r["split_after"] in selected]
        scans.append(dict(width=scan["width"], tested=len(scan["comparisons"]),
                          comparable=scan["comparable"], strongest=_by_direction(leaders),
                          candidate_passages=passages, omitted_details=len(leaders) - len(passages)))
    common = None
    if len(comparable) >= 2:
        common = _by_direction(sorted(set.intersection(*comparable)))
    return dict(scans=scans, comparable_scales=len(comparable), common_strongest=common)


def _completion(states, fill, windows):
    """One coherent hypothetical assignment shared by all uses of each cell."""
    column = [s if s in RESOLVED else fill for s in states]
    summary = rhythm(list(range(1, len(column) + 1)), column, [])
    edges = list(zip(column, column[1:]))
    return dict(positives=column.count(PRESENT), runs=len(summary["runs"]),
                longest_run=max((r["length"] for r in summary["runs"]), default=0),
                returns=len(summary["returns"]), positive_adjacencies=edges.count((PRESENT, PRESENT)),
                changes=sum(a != b for a, b in edges),
                boundaries=[dict(width=s["width"], strongest=_by_direction(_leaders(s)))
                            for s in sections(column, windows)["scans"]])


def _series(codes, states, intervals, thirds, families, plan):
    positions = list(range(1, len(states) + 1))
    pattern = rhythm(positions, states, intervals)
    parts = sections(states, plan["windows"])
    hits = pattern["occurrences"]
    unknown = [i for i, s in enumerate(states, 1) if s not in RESOLVED]
    runs = [{k: r[k] for k in ("start", "end", "length", "open_left", "open_right")}
            for r in pattern["runs"]]
    # Consecutive sightings within a run are already listed as 11 transitions.
    gaps = [dict(start=g["start"], end=g["end"], kind=g["kind"], distance=g["distance"],
                 intervening=g["intervening"], longest_no_cue_limits=g["longest_absence_limits"],
                 unresolved=[i for i in g["appearances"] if states[i-1] not in RESOLVED])
            for g in pattern["spacing"] if g["intervening"]]
    scenarios = {}
    if unknown:
        scenarios = {code: _completion(states, _STATES[code], plan["windows"]) for code in ("0", "1")}
    return dict(codes=codes, counts=_counts(pattern["counts"]), supported_positions=hits,
                unresolved_positions=unknown, first_supported=hits[0] if hits else None,
                possible_earlier=[i for i in unknown if hits and i < hits[0]],
                runs=runs, gaps=gaps, returns=[[g["start"], g["end"]] for g in pattern["returns"]],
                transitions=_transitions(states),
                sustained_changes_after=[c["after"] for c in parts["adjacent_changes"]
                                         if c["persists_on_both_sides"]],
                one_position_departures=parts["one_position_departures"],
                alternating_spans=parts["alternating_spans"],
                thirds=[_counts(counts(states[i-1] for i in segment)) for segment in thirds],
                intervals=[_interval(item) for item in pattern["concentrations"]],
                boundaries=_boundaries(parts, states, families, plan["limit"]),
                hypothetical_fill=scenarios)


def _mix(positions, positive, columns):
    """Distribution of supported cue occurrences only. Exclude derived pairs."""
    by_cue = distribution(positive, positions, "occurrence")
    by_position = distribution(positive, positions, "equal_look")
    return dict(interval=[positions[0], positions[-1]] if positions else None, n=len(positions),
                contributing_positions=by_cue["contributors"], occurrences=by_cue["occurrences"],
                unresolved_cells=sum(col[i-1] not in RESOLVED for i in positions for col in columns.values()),
                by_occurrence=by_cue["metrics"], equal_position=by_position["metrics"])


def _comparison(i, j, columns):
    """Compare jointly resolved cues at adjacent slots or the ends of a return."""
    retained, earlier, later, unknown = [], [], [], []
    for key, states in columns.items():
        a, b = states[i-1], states[j-1]
        if a not in RESOLVED or b not in RESOLVED:
            unknown.append(key)
        elif a == b == PRESENT:
            retained.append(key)
        elif a == PRESENT:
            earlier.append(key)
        elif b == PRESENT:
            later.append(key)
    union = len(retained) + len(earlier) + len(later)
    return dict(positions=[i, j], intended=len(columns), assessed=len(columns) - len(unknown),
                retained=retained, earlier_only=earlier, later_only=later, unresolved=unknown,
                jaccard=ratio(len(retained), union))


def _return_cues(i, j, columns, rows):
    result = _comparison(i, j, columns)
    earlier, later = rows[i-1]["regions"], rows[j-1]["regions"]
    result["reported_regions"] = {
        k: dict(earlier=list(earlier[k]) if k in earlier else None,
                later=list(later[k]) if k in later else None)
        for k in result["retained"] if k in earlier or k in later}
    return result


def _gallery(gallery, features, plan):
    name, rows = gallery["id"], gallery["rows"]
    n = len(rows)
    if not n or any(type(row["number"]) is not int or row["number"] != i
                    for i, row in enumerate(rows, 1)):
        raise ValueError("Expected an intact sequence of numbered gallery positions")
    if any(row["tests"][k] not in _STATES for row in rows for k in features):
        raise ValueError("Unknown gallery feature state")
    intervals = plan["intervals"].get(name, [])
    if any(type(a) is not int or type(b) is not int or not 1 <= a <= b <= n for a, b in intervals):
        raise ValueError("Expected inclusive intervals within the gallery")
    families = {k: groups.get(name, []) for k, groups in plan["families"].items()}
    positions, thirds = range(1, n + 1), _thirds(n)
    series, columns = {}, {}
    for key in features:
        codes = [state(row, key) for row in rows]
        columns[key] = [_STATES[c] for c in codes]
        series[key] = _series(codes, columns[key], intervals, thirds, families, plan)
    for a, b in plan["pairs"]:
        key = a + "+" + b
        if a == b or key in series:
            raise ValueError("Expected distinct ordered pairs")
        codes = [joint(row, (a, b)) for row in rows]
        series[key] = _series(codes, [_STATES[c] for c in codes], intervals, thirds, families, plan)
        series[key]["union"] = _union(columns[a], columns[b])
        series[key]["directed_transition"] = _transition(columns[a], columns[b])
    positive = {i: [k for k, col in columns.items() if col[i-1] == PRESENT] for i in positions}
    returns = sorted({tuple(pair) for item in series.values() for pair in item["returns"]})
    return dict(id=name, positions=n, series=series,
                reopened={k: [i for i in positions if k in rows[i-1]["conflicts"]] for k in features},
                recurring=[k for k, item in series.items() if item["counts"]["supported"] >= 2],
                undivided=_mix(positions, positive, columns),
                thirds=[_mix(segment, positive, columns) for segment in thirds],
                adjacent_cues=[_comparison(i, i+1, columns) for i in range(1, n)],
                return_cues=[_return_cues(i, j, columns, rows) for i, j in returns])


def analyze(data, plan):
    """Analyze normalized input and plan without changing either."""
    try:
        features, galleries = data["features"], data["galleries"]
        names = {g["id"] for g in galleries}
        if (len(galleries) not in (1, 2) or len(names) != len(galleries)
                or set(plan["intervals"]) - names or any(set(v) - names for v in plan["families"].values())):
            raise ValueError("Expected one or two distinct galleries with matching plan coordinates")
        if (len(features) < 2 or len(set(features)) != len(features)
                or any(not f or "+" in f for f in features)
                or not plan["windows"] or any(type(w) is not int or w < 1 for w in plan["windows"])
                or len(set(plan["windows"])) != len(plan["windows"])
                or type(plan["limit"]) is not int or plan["limit"] < 1):
            raise ValueError("Expected normalized gallery questions, windows and limit")
        results = [_gallery(g, features, plan) for g in galleries]
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Missing or unusable gallery structure input") from error
    return dict(
        status="exploratory_unreviewed", order="published_gallery",
        unit="Numbered foreground gallery position", galleries=results,
        method=[
            "Positions start at 1. Codes follow gallery order. Conflicts reopen as unresolved (?). "
            "Possible includes supported and unresolved. A zero means no visible cue at this scope.",
            "A+B requires both at the same position. Its union counts either or both once. "
            "Its directed transition tests A then B. "
            "All transitions use lag one. After identifies the source position.",
            "Run edges remain open at gallery limits and unresolved neighbors. A return requires "
            "only zeros between supported sightings. Other gaps retain their unresolved positions. "
            "Reported regions describe retained cues at return endpoints. Missing locations remain unknown.",
            "Thirds use nearest integer cuts. Cue distributions exclude derived pairs and use "
            "supported occurrences, then equal weight per contributing position. Jaccard uses jointly resolved cues.",
            "Each series compares one passage with every single split. Null width uses full flanks. "
            "Other widths need that many positions on each side. Shifts are right minus left.",
            "All largest nonzero absolute resolved shifts tie. Details follow split order up to the plan limit. "
            "Common strongest requires the same split and sign at every comparable scale, including full flanks.",
            "Direction holds only if the shift limits exclude zero. Test reopening one position or "
            "one numbered group per family scenario at that split, keeping all slots in place.",
            "Hypothetical fills apply one value to all unresolved cells throughout. These are sensitivity "
            "examples. They cannot identify the complete set of attainable outcomes.",
        ],
        limitations=[
            "Published neighbors supply no evidence of runway adjacency, elapsed time or unique appearances.",
            "A repeated cue or pair does not establish shared design identity, a bridge, progression or intent.",
            "Passages are exploratory. No declared chapters, calibrated thresholds or independent validation. "
            "Coverage, repeated designs and unseen views may change these results.",
        ])
