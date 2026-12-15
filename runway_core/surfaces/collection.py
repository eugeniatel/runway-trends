"""D93, D110–112, D129–131. Descriptive arithmetic on supplied reconciled units.

These functions do not query observations or promote drafts. Use a single
event, definition, naming depth, population and evidence basis per input.
"""

from collections import Counter, defaultdict

from ..observations import STATUSES
from ._common import array, diversity, flag, interval, names, number, obj, ratio, require, text


def _states(population, readings):
    keys = names(population)
    require(isinstance(readings, dict) and readings.keys() <= keys, "Unexpected unit")
    require(all(s in STATUSES for s in readings.values()), "Invalid D38 status")
    return {key: readings.get(key, "not_examined") for key in population}


def prevalence(population, readings, *, unit, basis):
    """D44. One assessed status per complete unit, never per capture."""
    text(unit, basis)
    counts = Counter(_states(population, readings).values())
    n = len(population)-counts["not_applicable"]
    p, a = counts["present"], counts["absent"]
    return dict(unit=unit, basis=basis, counts={k: counts[k] for k in STATUSES},
                **interval(p, n-p-a, n), resolved=ratio(p, p+a), resolution=ratio(p+a, n))


def pattern_prevalence(population, motifs, structural, *, unit="look"):
    """D129. Motifs and structural patterns may overlap. Both negatives required for union absence."""
    m, s = _states(population, motifs), _states(population, structural)
    union = {}
    for key in population:
        pair = {m[key], s[key]} - {"not_applicable"}
        if not pair:
            union[key] = "not_applicable"
        elif "present" in pair:
            union[key] = "present"
        elif pair == {"absent"}:
            union[key] = "absent"
        else:
            open_states = pair - {"absent"}
            union[key] = next(iter(open_states)) if len(open_states) == 1 else "indeterminate"
    return {name: prevalence(population, values, unit=unit, basis="visual")
            for name, values in (("motif", m), ("structural", s), ("inclusive", union))}


def design_inventory(event_id, population, applications):
    """At one artwork depth. One row per design application, after matching.

    Repeated views of an identical application collapse. A new category,
    placement, colorway or execution need not create another artwork.
    Unresolved identity is explicit None, never another design category.
    """
    text(event_id)
    looks = names(population)
    identities, unresolved = {}, []
    grouped = defaultdict(list)
    dimensions = ("category", "colorway", "layout", "execution", "placement")
    for row in array(applications):
        obj(row, ["event_id", "appearance_id", "application_id", "artwork_id"], dimensions)
        look, app, design = row["appearance_id"], row["application_id"], row["artwork_id"]
        text(look, app)
        require(look in looks and row["event_id"] == event_id, "Out-of-scope application")
        for name in dimensions + ("artwork_id",):
            if row.get(name) is not None:
                text(row[name])
        if app in identities:
            require(row == identities[app], "Conflicting application. Reconcile first.")
            continue
        identities[app] = row
        if design is None:
            unresolved.append(app)
        else:
            grouped[design].append(row)
    counts, designs = {}, {}
    for key, rows in sorted(grouped.items()):
        appearances = sorted({row["appearance_id"] for row in rows})
        counts[key] = len(appearances)
        designs[key] = dict(appearances=appearances, recurrence=len(appearances), applications=len(rows),
                            variants={d: sorted({row[d] for row in rows if row.get(d) is not None})
                                      for d in dimensions},
                            missing={d: sum(row.get(d) is None for row in rows) for d in dimensions})
    return dict(event_id=event_id, population=population, designs=designs, applications=len(identities),
                unresolved_applications=sorted(unresolved), design_look_pairs=sum(counts.values()),
                recurring=sum(n > 1 for n in counts.values()), resolved_diversity=diversity(counts))


def sequence(ordered, readings, *, reconciled):
    """D112/D131. One verified ordering scenario, without inference.

    Keep original source positions with each unit. Unknown slots break
    observed runs and adjacencies. Never bridge gaps or assume independence.
    """
    flag(reconciled)
    require(reconciled, "Reconcile presentation order before calculating transitions")
    keys = []
    for entry in array(ordered):
        obj(entry, ["appearance_id", "source_positions"])
        text(entry["appearance_id"])
        require(isinstance(entry["source_positions"], dict) and entry["source_positions"],
                "Preserve the original positions")
        text(*entry["source_positions"])
        for position in entry["source_positions"].values():
            require(type(position) is int and position > 0, "Use positive source positions")
        keys.append(entry["appearance_id"])
    states = _states(keys, readings)
    rows, runs, transitions = [], [], []
    for i, key in enumerate(keys):
        status = states[key]
        rows.append(dict(ordered[i], position=i+1, normalized=ratio(i, len(keys)-1), status=status))
        if status == "present":
            if not i or states[keys[i-1]] != "present":
                runs.append([])
            runs[-1].append(key)
        if i and {states[keys[i-1]], status} <= {"present", "absent"}:
            transitions.append(dict(first=keys[i-1], second=key, before=states[keys[i-1]], after=status))
    return dict(rows=rows, supported_runs=runs, observed_transitions=transitions,
                unresolved_adjacencies=max(len(keys)-1, 0)-len(transitions))


def change_bounds(before, after):
    """D64/D96/D112. Conservative bounds for two compatible fixed populations."""
    for bounds in (before, after):
        lo, hi = array(bounds, 2)
        require(0 <= number(lo) <= number(hi) <= 1, "Expected share bounds")
    low, high = after[0]-before[1], after[1]-before[0]
    return dict(lower=low, upper=high, direction="increase" if low > 0 else "decrease" if high < 0
                else "equal" if low == high == 0 else "unresolved")


def audit(population, reference, proposed, *, task):
    """D96/D114/D132. Diagnostic arithmetic for one task and stratum.

    Call separately for localization, ownership, classification, attribution,
    relationship pairs (including candidate omissions), and aggregate claims.
    Inputs must be aligned externally. No independence, transfer performance
    or acceptance follows from comparing two supplied sets of statuses.
    """
    text(task)
    ref, out = _states(population, reference), _states(population, proposed)
    resolved = {"present", "absent"}
    pairs = Counter((ref[k], out[k]) for k in population)
    n = sum(v in resolved for v in ref.values())
    tp, tn = pairs["present", "present"], pairs["absent", "absent"]
    fp, fn = pairs["absent", "present"], pairs["present", "absent"]
    answered = tp + tn + fp + fn
    return dict(task=task, population=len(population), resolved_reference=n,
                missing_reference=len(population)-n, answered=answered,
                abstained_on_resolved=n-answered,
                answered_without_resolved_reference=sum(
                    ref[k] not in resolved and out[k] in resolved for k in population),
                true_positive=tp, true_negative=tn, false_positive=fp, false_negative=fn,
                precision=ratio(tp, tp+fp), recall=ratio(tp, sum(v == "present" for v in ref.values())),
                resolution=ratio(answered, n), conditional_error=ratio(fp+fn, answered),
                signed_prevalence_error=ratio(fp-fn, n) if answered == n else None,
                breakdown=[dict(reference=a, proposed=b, count=v) for (a, b), v in sorted(pairs.items())])
