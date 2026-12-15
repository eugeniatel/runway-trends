"""Exploratory same-position pairs in unreviewed galleries (D63–68, D175–180).

The search ledger keeps all trials. Rankings point to a shared set of detailed
findings by canonical pair key. A plan can request either or both directions.
No measurement, appearance identity or independence is assumed.
"""

from collections import Counter
from itertools import combinations

from .common import joint, state

__all__ = ["analyze"]

# This order is a review convention, independent of the descriptive rankings.
_CHECKS = {
    "unresolved_gallery_difference": "Check open joint readings on both sides of the comparison.",
    "possible_first_support": "Inspect the open positions before ruling out a pairing.",
    "possible_recurrence": "Check whether another position supports the observed pairing.",
    "disputed_readings": "Reconcile the recorded cue with the conflicting reading and matched view.",
    "unresolved_overlap_direction": "Resolve both cues, including gaps affecting only the margins.",
    "recurrence_in_one_group": "Challenge the proposed group and look for support outside it.",
    "single_support": "Verify the sole supporting position and search for omissions.",
    "single_one_sided_exception": "Check the sole observed departure in the affected direction.",
    "check_missing_combination": "Check that the definitions and opportunities permit overlap.",
    "incomplete_readings": "Inspect unexamined cues and seek clearer views for unresolved ones.",
}
_PRIORITIES = tuple(_CHECKS)


def _counts(n, present, absent):
    resolved = present + absent
    return dict(eligible=n, present=present, absent=absent, unresolved=n - resolved,
                bounds=[present / n, (n - absent) / n], coverage=resolved / n,
                resolved_share=present / resolved if resolved else None)


def _marginal(rows, feature):
    """Keep the original gaps distinct even when a dispute reopens the reading."""
    evidence = {code: [] for code in ("1", "0", "?", "x", "u")}
    conflicts = []
    for row in rows:
        evidence[state(row, feature, disputed=False)].append(row["number"])
        if feature in row["conflicts"]:
            conflicts.append(row["number"])
    counts = Counter(state(row, feature) for row in rows)
    return dict(_counts(len(rows), counts["1"], counts["0"]),
                as_recorded=evidence, conflicts=conflicts)


def _max_product(a, b, free):
    """Split free positions as evenly as the two fixed lower limits allow."""
    total = a + b + free
    x = max(a, min(total - b, total // 2))
    return x * (total - x)


def _overlap(cells, n):
    """Joint share minus product of marginal shares on *the same* positions.

    With cells a=11, b=10, c=01, d=00 this is (ad-bc)/n². To maximize,
    complete every partly known row on the diagonal, then distribute fully
    unknown rows to maximize ad. Reverse the roles for the minimum. This
    avoids combining incompatible marginal and joint endpoints.
    """
    a, b, c, d = (cells[k] for k in ("11", "10", "01", "00"))
    high = _max_product(a + cells["1?"] + cells["?1"],
                        d + cells["0?"] + cells["?0"], cells["??"]) - b * c
    low = a * d - _max_product(b + cells["1?"] + cells["?0"],
                               c + cells["0?"] + cells["?1"], cells["??"])
    if low > 0:
        direction = "above_product"
    elif high < 0:
        direction = "below_product"
    elif low == high == 0:
        direction = "at_product" if min(a + b, c + d, a + c, b + d) else "no_contrast"
    else:
        direction = "unresolved"
    return dict(direction=direction, bounds_pp=[100 * low / (n * n), 100 * high / (n * n)])


def _conditional(both, given_only, other_only, neither):
    yes, no = both + given_only, other_only + neither
    return dict(with_n=yes, without_n=no, with_share=both / yes if yes else None,
                without_share=other_only / no if no else None)


def _outcome(counts, complete, constants):
    if counts["present"]:
        return "recurrent" if counts["present"] > 1 else "observed_once"
    if counts["unresolved"]:
        return "unresolved_presence"
    if complete < counts["eligible"]:
        return "ruled_out_with_incomplete_margins"
    return "no_contrast" if constants else "no_overlap"


def _trial(gallery, pair, families):
    rows, name = gallery["rows"], gallery["id"]
    positions = {"1": [], "0": [], "?": []}
    cells = Counter()
    exceptions = {"10": [], "01": [], "00": []}
    disputed, incomplete = [], []
    for row in rows:
        number = row["number"]
        positions[joint(row, pair)].append(number)
        code = "".join(state(row, f) for f in pair).replace("x", "?").replace("u", "?")
        cells[code] += 1
        if code in exceptions:
            exceptions[code].append(number)
        if "?" in code:
            incomplete.append(number)
        if any(f in row["conflicts"] for f in pair):
            disputed.append(number)

    support, contrary = positions["1"], positions["0"]
    counts = _counts(len(rows), len(support), len(contrary))
    a, b, c, d = (cells[k] for k in ("11", "10", "01", "00"))
    complete = a + b + c + d
    constants = [f for f, p in zip(pair, (a + b, a + c)) if complete and p in (0, complete)]
    confined = {}
    if a > 1:
        witnesses = set(support)
        for scenario, assignments in sorted(families.items()):
            for group in assignments.get(name, []):
                if witnesses.issubset(group):
                    confined[scenario] = list(group)
                    break
    original = None
    if disputed:
        raw = Counter(joint(row, pair, disputed=False) for row in rows)
        original = _counts(len(rows), raw["1"], raw["0"])

    return dict(outcome=_outcome(counts, complete, constants), joint=counts,
                support=support, contrary=contrary, unresolved=positions["?"],
                left_only=exceptions["10"], right_only=exceptions["01"], neither=exceptions["00"],
                complete=complete, incomplete=incomplete, constants_on_complete=constants,
                right_given_left_on_complete=_conditional(a, b, c, d),
                left_given_right_on_complete=_conditional(a, c, b, d),
                overlap_minus_product=_overlap(cells, len(rows)), disputed=disputed,
                joint_before_reopening=original, recurrence_in_one_group=confined)


def _compare(left, right):
    """D64 second minus first. Classify exact endpoints before division."""
    a, b = left["joint"], right["joint"]
    n, m = a["eligible"], b["eligible"]
    lo = n * b["present"] - m * (a["present"] + a["unresolved"])
    hi = n * (b["present"] + b["unresolved"]) - m * a["present"]
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    x, y = (t["overlap_minus_product"]["direction"] for t in (left, right))
    shared = x if x == y and x in ("above_product", "below_product") else None
    return dict(direction=direction, bounds_pp=[100 * lo / (n * m), 100 * hi / (n * m)],
                observed_in_both=bool(a["present"] and b["present"]),
                shared_direction=shared, opposite_directions={x, y} == {"above_product", "below_product"})


def _review(trials, comparison):
    """Collect reasons across galleries, then apply the declared review order."""
    reasons = set()
    if comparison and comparison["direction"] == "unresolved":
        reasons.add("unresolved_gallery_difference")
    for t in trials:
        if t["outcome"] == "unresolved_presence":
            reasons.add("possible_first_support")
        if t["outcome"] == "observed_once":
            reasons.add("single_support")
            if t["unresolved"]:
                reasons.add("possible_recurrence")
        if t["outcome"] == "no_overlap":
            reasons.add("check_missing_combination")
        if t["support"] and (len(t["left_only"]) == 1 or len(t["right_only"]) == 1):
            reasons.add("single_one_sided_exception")
        if t["disputed"]:
            reasons.add("disputed_readings")
        if t["overlap_minus_product"]["direction"] == "unresolved":
            reasons.add("unresolved_overlap_direction")
        if t["recurrence_in_one_group"]:
            reasons.add("recurrence_in_one_group")
        if t["incomplete"]:
            reasons.add("incomplete_readings")
    return sorted(reasons, key=_PRIORITIES.index)


def _nearest_zero(bounds):
    return min(map(abs, bounds))


def _rank(findings, names, limit):
    """All keys break ties lexically. Selection never changes the trial ledger."""
    by_gallery = {}
    shared, directions, differences, review = [], [], [], []
    for name in names:
        supported = []
        for key, item in findings.items():
            t = item["galleries"][name]
            if t["support"]:
                supported.append((-len(t["support"]), -t["complete"], key))
        by_gallery[name] = [k for _, _, k in sorted(supported)[:limit]]

    for key, item in findings.items():
        trials = item["galleries"].values()
        reasons = item["review_reasons"]
        if reasons:
            review.append((_PRIORITIES.index(reasons[0]), -sum(len(t["disputed"]) for t in trials),
                           -sum(len(t["unresolved"]) for t in trials), key))
        comparison = item["comparison"]
        if not comparison:
            continue
        if comparison["observed_in_both"]:
            shared.append((-min(t["joint"]["bounds"][0] for t in trials), key))
        if comparison["shared_direction"]:
            directions.append((-min(_nearest_zero(t["overlap_minus_product"]["bounds_pp"])
                                    for t in trials), key))
        if comparison["direction"] in ("higher", "lower"):
            differences.append((-_nearest_zero(comparison["bounds_pp"]), key))

    def top(items):
        return [entry[-1] for entry in sorted(items)[:limit]]

    return dict(by_gallery=by_gallery, shared=top(shared), shared_directions=top(directions),
                differences=top(differences)), top(review)


def _screen(data, plan):
    features, galleries = data["features"], data["galleries"]
    names = [g["id"] for g in galleries]
    limit = plan["limit"]
    if (any(not isinstance(s, str) or not s.strip() for s in names + features)
            or len(set(features)) != len(features) or len(features) < 2 or any("+" in f for f in features)
            or len(names) not in (1, 2) or len(set(names)) != len(names)
            or type(limit) is not int or limit < 1):
        raise ValueError("Expected distinct features, one or two galleries and a positive limit")
    requested = {}
    for pair in plan["pairs"]:
        if len(pair) != 2 or len(set(pair)) != 2 or not set(pair).issubset(features):
            raise ValueError("Expected two distinct known questions")
        requested.setdefault("+".join(sorted(pair)), []).append(list(pair))

    margins = {}
    for g in galleries:
        rows = g["rows"]
        if not rows or any(row["number"] != i for i, row in enumerate(rows, 1)):
            raise ValueError("Expected every numbered gallery position")
        margins[g["id"]] = {f: _marginal(rows, f) for f in features}

    findings, ledger = {}, {}
    for pair in combinations(sorted(features), 2):
        key = "+".join(pair)
        trials = {g["id"]: _trial(g, pair, plan["families"]) for g in galleries}
        comparison = _compare(*trials.values()) if len(names) == 2 else None
        reasons = _review(trials.values(), comparison)
        findings[key] = dict(pair=list(pair), requested_as=requested.get(key, []), galleries=trials,
                             comparison=comparison, review_reasons=reasons)
        summaries = {
            name: dict(outcome=t["outcome"], present=len(t["support"]), complete=t["complete"],
                       unresolved=len(t["unresolved"]), overlap=t["overlap_minus_product"]["direction"])
            for name, t in trials.items()
        }
        ledger[key] = dict(requested=key in requested, galleries=summaries,
                           review_reason=reasons[0] if reasons else None,
                           difference=comparison["direction"] if comparison else None)

    ranked, review = _rank(findings, names, limit)
    retained = set(requested).union(review, ranked["shared"], ranked["shared_directions"],
                                    ranked["differences"], *ranked["by_gallery"].values())
    outcomes = {name: dict(Counter(item["galleries"][name]["outcome"] for item in findings.values()))
                for name in names}
    return dict(
        status="unreviewed_exploratory", unit="numbered_foreground_gallery_position",
        search=dict(features=list(features), gallery_order=names,
                    positions={g["id"]: len(g["rows"]) for g in galleries},
                    outcomes=outcomes,
                    pairs_per_gallery=len(ledger), trials=len(ledger) * len(names),
                    requested_pairs=[list(p) for p in plan["pairs"]], limit=limit, ledger=ledger,
                    scope="All unordered visible question pairs at every position. No exclusions, "
                          "subsets or windows. Requested directions share one exploratory trial. "
                          "Left and right refer to features in the canonical pair, in lexical order."),
        marginals=margins, ranked=ranked, review=review,
        findings={key: findings[key] for key in sorted(retained)},
        selection=dict(
            by_gallery="Positive joint counts descending, then jointly classified positions descending.",
            shared="Support in both galleries, by the smaller minimum joint share descending.",
            shared_directions="Same strict side of the product of marginal shares throughout both "
                              "ranges, by the smaller guaranteed absolute gap descending.",
            differences="Second gallery minus first joint share. Strict directions by minimum absolute "
                        "gap in percentage points descending. Only an exact zero counts as equal.",
            review_order=list(_PRIORITIES), review_checks=dict(_CHECKS),
            review="First applicable reason, then more disputed positions, then more unresolved "
                   "joint readings. Review cost unknown.",
            ties="Lexical pair order breaks remaining ties for display. Each list is capped separately. "
                 "Findings retain every listed or requested pair, including failures."),
        inference=None, design_relevance=None,
        limitations=[
            "Zero means no visible cue. Disputes reopen to unknown. Bounds vary unresolved labels "
            "freely, holding other draft labels fixed. Errors and omitted positions remain unmeasured.",
            "Overlap minus the product of marginal shares is descriptive. Constant cues, shared "
            "definitions, related designs, framing and visibility can explain repeated pairings.",
            "Same position alone cannot establish shared ownership, simultaneous states or dependence. "
            "Group checks only flag recurrence confined to one proposed group within a scenario.",
            "Ranks can change after review. No calibrated importance, independent validation, line "
            "eligibility, novelty, historical trend, meaningful stability or adoption is established.",
            "Review disputed and unresolved positions in matched views, contrast one-sided exceptions "
            "and check whole positions independently for missed cues. Reassess after revisions.",
        ])


def analyze(data, plan):
    """Screen normalized gallery inputs and return a detached JSON-compatible draft."""
    try:
        return _screen(data, plan)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("Invalid gallery discovery inputs") from exc
