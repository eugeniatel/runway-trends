"""D175–D177. Retain the entire declared search, including unsuccessful trials."""

from collections import Counter
from itertools import combinations
from math import comb

from .evidence import Cell, coverage, fields, label, names


def placement_reference(positions, positives, width, *, assumption):
    """Exact hypothetical D177 reference for one binary trait and one width.

    The only implemented model is assumption="uniform_fixed_total". The
    closing event is specified in advance. The scan admits every contiguous
    window of the same width. Neither evaluates a selected real-world claim.
    """
    n, k, w = positions, positives, width
    if (any(type(x) is not int for x in (n, k, w)) or not 0 <= k <= n or not 1 <= w <= n):
        raise ValueError("Expected a fixed binary population and a feasible window")
    args = dict(positions=n, positives=k, width=w, assumption=label(assumption),
                scope="Hypothetical placements of one trait, one fixed width, no constraints or tuning.")
    if assumption != "uniform_fixed_total":
        return dict(args, fixed_close=None, scanned_anywhere=None,
                    withheld_reason="No reference for this dependence or selection model.")
    total = comb(n, k)
    # n-k zeros define n-k+1 places for runs of positives. Inclusion-exclusion
    # over runs of length >=w counts each arrangement once, even for overlaps.
    gaps = n - k + 1
    anywhere = sum((-1) ** (i + 1) * comb(gaps, i) * comb(n - i * w, k - i * w)
                   for i in range(1, min(gaps, k // w) + 1))
    closing = comb(n - w, k - w) if k >= w else 0

    def outcome(favorable, windows):
        return dict(favorable=favorable, arrangements=total, probability=favorable / total, windows=windows)

    return dict(args, fixed_close=outcome(closing, 1), scanned_anywhere=outcome(anywhere, n - w + 1),
                withheld_reason=None, model="Every placement of the fixed positives is equally likely.")


def _trials(search, categories, mode):
    fields(search, set(), {"combinations", "widths"})
    if len(search) != 1:
        raise ValueError("Declare either combinations or widths")
    if "widths" in search:
        widths = search["widths"]
        if (mode != "screened" or not isinstance(widths, list) or not widths
                or any(type(w) is not int or not 2 <= w <= len(categories) for w in widths)
                or len(set(widths)) != len(widths)):
            raise ValueError("Use distinct feasible widths only for screened searches")
        return [list(c) for w in widths for c in combinations(sorted(categories), w)]
    items = search["combinations"]
    if not isinstance(items, list) or not items:
        raise ValueError("Declare at least one combination")
    trials = [sorted(names(c, categories)) for c in items]
    if any(len(c) < 2 for c in trials) or len(set(map(tuple, trials))) != len(items):
        raise ValueError("Choose distinct combinations of at least two different categories")
    return trials


def _joint(cells):
    if any(c.status == "not_applicable" for c in cells):
        decision = "not_applicable"
    elif any(c.status == "absent" for c in cells):
        decision = "absent"
    elif all(c.status == "present" for c in cells):
        decision = "present"
    else:
        decision = "unresolved"
    return Cell(decision, all(c.adequate for c in cells), any(c.disputed for c in cells))


def _classify(counts, complete, constants, related):
    n, p = counts["eligible"], counts["present"]
    if not n:
        return "no_eligible_opportunities"
    if p:
        return "observed_once" if p == 1 else "recurrent"
    if len(complete) < n or len(counts["adequate"]) < n:
        return "insufficient_observation"
    if constants or related:
        return "no_informative_contrast"
    return "missing_combination"


def _evaluate(traits, matrix, looks, features, families, dependencies):
    joint = {k: _joint([matrix[t][k] for t in traits]) for k in looks}
    counts = coverage(joint)
    complete = [k for k in looks if all(matrix[t][k].resolved for t in traits)]
    margins = {t: sum(matrix[t][k].status == "present" for k in complete) for t in traits}
    constants = [t for t in traits if complete and margins[t] in (0, len(complete))]
    related = [list(pair) for pair in combinations(traits, 2)
               if features[pair[0]] & features[pair[1]]]
    dependent = [item for item in dependencies if set(item["traits"]) <= set(traits)]
    same_pattern = [list(pair) for pair in combinations(traits, 2)
                    if complete and all(matrix[pair[0]][k].status == matrix[pair[1]][k].status
                                        for k in complete)]
    missing = {k: [t for t in traits if matrix[t][k].status == "absent"] for k in complete}
    differences = {k: v for k, v in missing.items() if v}
    nearest = min(map(len, differences.values()), default=None)
    exceptions = {t: [k for k, absent in differences.items() if absent == [t]] for t in traits}
    variations = {t: dict(all_others_present=counts["present"] + len(exceptions[t]),
                          added_exclusions=exceptions[t]) for t in traits}
    challenges = ["Check participant scope and placement on independently reviewed views.",
                  "Shared framing, visibility or repeated styling can produce the same pattern."]
    if constants:
        challenges.append("Constant constituents cannot diagnose dependence.")
    if related or same_pattern or dependent:
        challenges.append("Inspect overlapping definitions and correlated labels before interpreting recurrence.")
    if len(complete) != counts["eligible"] or counts["disputed"]:
        challenges.append("Unresolved observations or eligibility may alter the comparison.")
    by_family = {name: sorted(set(ids) & set(counts["support"])) for name, ids in families.items()}
    supporting_families = [name for name, ids in by_family.items() if ids]
    outside = sorted(set(counts["support"]).difference(*families.values()))
    if counts["present"] > 1 and any(len(by_family[f]) == counts["present"] for f in supporting_families):
        challenges.append("All supported occurrences fall in one declared family.")
    omit_family = {}
    for name, ids in families.items():
        if len(ids) > 1:
            omitted = set(ids)
            remainder = coverage({k: v for k, v in joint.items() if k not in omitted})
            omit_family[name] = {k: remainder[k] for k in ("eligible", "present", "bounds")}
    outcome = _classify(counts, complete, constants, related or dependent)
    return dict(traits=traits, outcome=outcome, counts=counts,
                candidate=outcome in ("recurrent", "observed_once", "missing_combination"),
                complete=complete, positive_margins_on_complete=margins, constants=constants,
                shared_feature_pairs=related, identical_patterns=same_pattern, dependencies=dependent,
                nearest_counterexamples={k: v for k, v in differences.items() if len(v) == nearest},
                departures=variations,
                single_exceptions=[v[0] for v in exceptions.values() if len(v) == 1 and counts["present"]],
                support_by_family=by_family, support_outside_families=outside,
                omit_repeated_family=omit_family,
                undisputed=coverage({k: v for k, v in joint.items() if not v.disputed}),
                adequate_complete=coverage({k: joint[k] for k in complete if joint[k].adequate}),
                challenges=challenges)


def search(spec, categories, matrix, looks, evidence):
    trials = _trials(spec["search"], categories, spec["mode"])
    dependencies = spec.get("dependencies", [])
    if not isinstance(dependencies, list):
        raise ValueError("Expected a list of dependencies")
    for item in dependencies:
        fields(item, {"traits", "reason"})
        label(item["reason"])
        if len(names(item["traits"], categories)) < 2:
            raise ValueError("Name at least two dependent traits")
    features = {t: {evidence[a]["feature_id"] for a in aliases} for t, aliases in categories.items()}
    rows = []
    for traits in trials:
        unavailable = {a: evidence[a]["withheld_reason"] for t in traits for a in categories[t]
                       if evidence[a]["withheld_reason"]}
        if unavailable:
            row = dict(traits=traits, outcome="withheld", counts=None, candidate=False, reasons=unavailable)
        else:
            row = _evaluate(traits, matrix, looks, features, spec.get("families", {}), dependencies)
        row["trial"] = len(rows) + 1
        rows.append(row)
    candidates = [r for r in rows if r["candidate"]]
    ranked = sorted(candidates, key=lambda r: (-r["counts"]["present"], -len(r["complete"]), r["traits"]))
    for rank, row in enumerate(ranked, 1):
        row["rank"] = rank
    return dict(mode=spec["mode"], trials=rows, outcomes=dict(Counter(r["outcome"] for r in rows)),
                ranked_trials=[r["trial"] for r in ranked],
                selection="Retain all trials. Review recurrences, single occurrences and complete, "
                          "adequately observed missing combinations with varying constituents and "
                          "no shared feature or declared dependency.",
                ranking="Distinct supported looks descending, then complete opportunities descending, "
                        "then category names. Review order only.",
                scope="All named traits in the same appearance, possibly in different states or on different "
                      "participants. No claim of simultaneous visibility, shared ownership or dependence.",
                inference=None)
