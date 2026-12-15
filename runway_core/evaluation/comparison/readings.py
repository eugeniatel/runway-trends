"""D38, D42, D44, D174. Compare supplied decisions and arithmetic separately."""

from collections import Counter, defaultdict
from fractions import Fraction

from research.metrics import STATUSES
from ...observations.storage import dump, text
from ...visual.adapters import fields

RESOLVED = ("present", "absent")
TOTALS = ("present", "eligible", "unresolved")


def mapping(value):
    if not isinstance(value, dict):
        raise ValueError("Expected an object keyed by explicit identifiers")
    text(*value)


def number(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer")
    return value


def ratio(a, b):
    return a / b if b else None


def validate_counts(data):
    fields(data, TOTALS)
    if number(data["present"]) + number(data["unresolved"]) > number(data["eligible"]):
        raise ValueError("Inconsistent D44 count")


def state(row):
    return row.get("status") if isinstance(row, dict) else row


def validate_rows(rows):
    mapping(rows)
    for row in rows.values():
        if isinstance(row, dict):
            fields(row, ("status", "value"))
            if row["status"] != "present" and row["value"] is not None:
                raise ValueError("Supply a value only for a present reading")
        if state(row) not in STATUSES:
            raise ValueError("Expected a D38 status")


def _outcome(left, right):
    a, b = state(left), state(right)
    if b is None:
        return "no_reference"
    if b == "not_applicable":
        return "inapplicable" if a in (None, b) else "eligibility_disagreement"
    if b not in RESOLVED:
        return "unresolved_reference"
    if a is None or a == "not_examined":
        return "missed_positive" if b == "present" else "unexamined_negative"
    if a == "not_applicable":
        return "eligibility_disagreement"
    if a not in RESOLVED:
        return "withheld_positive" if b == "present" else "withheld_negative"
    if a != b:
        return "false_absence" if b == "present" else "false_positive"
    if a == "absent":
        return "both_absent"
    if isinstance(left, dict) or isinstance(right, dict):
        if not all(isinstance(x, dict) and x["value"] is not None for x in (left, right)):
            return "unresolved_value"
        if dump(left["value"]) != dump(right["value"]):
            return "different_value"
    return "matched_positive"


def readings(left, right, complete):
    """A missing reference row cannot establish a negative, even on a complete list."""
    outcomes = defaultdict(list)
    for key in sorted(left.keys() | right.keys()):
        outcomes[_outcome(left.get(key), right.get(key))].append(key)
    positives = sum(state(v) == "present" for v in right.values())
    attempted = sum(state(v) == "present" for v in left.values())
    hits = len(outcomes.get("matched_positive", []))
    usable = complete and all(state(v) in (*RESOLVED, "not_applicable") for v in right.values())
    assessed = usable and not any(k in outcomes for k in (
        "no_reference", "eligibility_disagreement", "unresolved_value"))
    return dict(outcomes=dict(outcomes), reference_positives=positives, proposed_positives=attempted,
                matched_positives=hits, reference_states=dict(Counter(map(state, right.values()))),
                candidate_states=dict(Counter(map(state, left.values()))),
                omitted_ids=sorted(right.keys() - left.keys()),
                jointly_resolved=sum(state(left[k]) in RESOLVED and state(right[k]) in RESOLVED
                                     for k in left.keys() & right.keys()),
                precision=ratio(hits, attempted) if assessed else None,
                recall=ratio(hits, positives) if assessed else None)


def _shares(values):
    p, n, u = (values[k] for k in TOTALS)
    return dict(minimum=ratio(p, n), maximum=ratio(p + u, n),
                resolved_share=ratio(p, n - u), resolution_coverage=ratio(n - u, n))


def counts(left, right, complete):
    # Keep the integer changes even when a point estimate is undefined.
    delta = {k: left[k] - right[k] for k in TOTALS}
    points = bounds = None
    if complete and left["eligible"] and right["eligible"]:
        def limits(c):
            return [Fraction(c["present"] + i, c["eligible"]) for i in (0, c["unresolved"])]
        lo, hi = limits(left)
        low, high = limits(right)
        bounds = [float(100 * (lo - high)), float(100 * (hi - low))]
        if lo == hi and low == high:
            points = bounds[0]
    return dict(delta=delta, percentage_points=points, percentage_point_bounds=bounds,
                candidate=_shares(left), reference=_shares(right))


def recount(rows, reported):
    """Keep discrepancies for inspection. Never correct a supplied total in place."""
    c = Counter(map(state, rows))
    eligible = len(rows) - c["not_applicable"]
    actual = dict(present=c["present"], eligible=eligible,
                  unresolved=eligible - c["present"] - c["absent"])
    return dict(from_readings=actual, reported_minus_readings={
        k: reported[k] - actual[k] for k in TOTALS} if reported is not None else None)
