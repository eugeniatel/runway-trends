"""D35–46, D63–68 and D151. Align questions in two fixed collections.

    from runway_core.compare import alignment
    pair = alignment.align(left, right, {
        "skirt": {"left": "skirt", "right": "visible_skirt"},
        "coat": {"left": "coat", "right": "coat"}})
    match = pair["matches"]["skirt"]
    if match["status"] == "comparable":
        q = pair["right"]["questions"][match["right"]]
        counts = q["payload"]["reports"][q["scenario"]]["counts"]

Use collection.build datasets, optionally with orders and transitions. A
malformed request or inconsistent snapshot raises ValueError. A well-formed
match can be blocked independently of other matches. Only comparable matches
can support comparisons. prevalence_available means both selected reports
allow classification bounds. Check unresolved counts before using a point
estimate. Eligibility assignments and identifiers stay local.

For different wording of the same measured scope, name the exact scope on
each side and document the shared population and rationale, for example

    {"skirt": {"left": "forms", "right": "skirts", "scope_correspondence": {
        "left": "All L walks", "right": "Every registered R appearance",
        "common_scope": "All registered appearances once per event",
        "basis": "Both rosters include every walk and fold replays into it."}}}

This supplied judgment covers only the scope wording. It cannot recode
qualifiers, reconcile different roles, or establish family identity. This
module checks local consistency. Rebuild both datasets and replay before
reuse to check current evidence and pin ownership in the work database.
"""

from collections.abc import Mapping

from ._snapshot import require, snapshot

__all__ = ["align"]

SIDES = ("left", "right")
FIELDS = ("feature_id", "question", "unit", "target_unit", "basis", "level",
          "qualifier", "value", "methodology")


def _events(left, right):
    limits = [
        "Two fixed events only. Appearance, family, source and other local IDs do not pair events.",
        "Alignment establishes a common question only. Coverage, view comparability, source "
        "independence and classification accuracy require separate evidence.",
        "Classification bounds concern the selected populations. They exclude omitted appearances "
        "and errors in accepted readings."
    ]
    keys = ("scope", "line", "season", "year", "positioning", "format", "exclusions", "limitations")
    differences = [k for k in keys if left["event"][k] != right["event"][k]]
    if differences:
        limits.append("Event selection or presentation differs in " + ", ".join(differences) + ".")
    for side, data in zip(SIDES, (left, right)):
        event = data["event"]
        size, total, gaps = len(data["appearances"]), event["verified_total"], event["sequence_gaps"]
        if not event["scope"]:
            limits.append(f"{side} lacks a documented event scope. Use only the named roster.")
        if total is None:
            limits.append(f"{side} has {size} registered appearances and no verified event total.")
        elif size != total:
            limits.append(f"{side} has {size} registered appearances against a verified total of "
                          f"{total}. Restrict descriptions to the registered population.")
        if event["expected"] is not None and event["expected"] != size:
            limits.append(f"{side} has a different expected and registered appearance count.")
        if gaps is None:
            limits.append(f"{side} sequence completeness is unknown.")
        elif gaps:
            limits.append(f"{side} has {gaps} recorded sequence gaps.")
        for key in ("exclusions", "limitations"):
            if event[key]:
                limits.append(f"{side} event {key} include {event[key]}")
    return limits


def _roles(frame):
    """Compare declared opportunities and bound roles, never endpoint names or frequencies."""
    # The bilateral appearance policy always creates *both* side slots,
    # including missing ones. A gap on one side affects evidence coverage.
    bilateral = frame["policy"]["rollup"] == "both_sides"
    declared = {(t["unit"], t["region"], None if bilateral else t["side"], t["requirement"], t["basis"])
                for t in frame["population"]["targets"]}
    states = {(s["appearance_id"], s["state_id"]): s["description"]
              for s in frame["population"]["states"]}
    bound = {(s["region"], None if bilateral else s["side"], s["entity_kind"], s.get("predicate"),
              len(s["participants"]), states.get((s["appearance_id"], s["state_id"])))
             for s in frame["slots"] if s["entity_id"] is not None}
    return declared, bound


def _sources(payload, report):
    """D36. Selected target assessments by local source. Captures can overlap."""
    from collections import defaultdict

    included = {s["slot_id"] for s in report["opportunities"] if not s["exclusion"]}
    grouped = defaultdict(list)
    for row in payload["inputs"]:
        if row["slot_id"] in included:
            for check in row["assessments"]:
                grouped[check["source_id"]].append(check)
    return {source: dict(targets=len({r["target_id"] for r in checks}),
                         adequate_targets=len({r["target_id"] for r in checks if r["adequate"]}),
                         views=len({r["view_id"] for r in checks}),
                         captures=len({r["capture_id"] for r in checks}))
            for source, checks in sorted(grouped.items())}


def _coverage(side, dataset, alias, cautions):
    q, r = dataset["questions"][alias], dataset["rosters"][alias]
    p = q["payload"]
    report = p["reports"][q["scenario"]]
    counts = report["counts"]
    eligible = counts["eligible"]
    represented = {m["appearance_id"] for m in report["members"]}
    outside = sorted(set(dataset["appearances"]) - represented)
    if outside:
        cautions.append(f"{side} has {len(outside)} registered appearances without a roster member.")
    if report["withheld_reason"]:
        cautions.append(f"{side} prevalence is withheld. " + report["withheld_reason"])
    if not eligible:
        cautions.append(f"{side} has an empty eligible population and no prevalence estimate.")
    if report["assignment"]:
        cautions.append(f"{side} eligibility is conditional on scenario {q['scenario']!r}. "
                        "Check alternative assignments separately.")
    if report["exclusions"] or counts["not_applicable"]:
        cautions.append(f"{side} has excluded opportunities. Retain the reasons and eligible denominator.")
    if counts["unresolved"]:
        cautions.append(f"{side} has {counts['unresolved']} unresolved of {eligible} eligible units, "
                        f"including {counts['not_examined']} not examined.")
    if report["gaps"]:
        cautions.append(f"{side} has reading gaps ({', '.join(sorted(report['gaps']))}).")
    if p["basis"] == "claim":
        cautions.append(f"{side} measures attributed source claims. Visual adequacy is undefined.")
    elif counts["adequate"] < eligible:
        cautions.append(f"{side} has documented adequate evidence for {counts['adequate']} of "
                        f"{eligible} eligible units.")
    if not q["source_versions"] or None in q["source_versions"].values():
        cautions.append(f"{side} has missing source or version information.")
    return dict(pin=q["pin"], roster=r["pin"], rule_revision=p["rule_revision"],
                scope=p["scope"], basis=p["basis"], scenario=q["scenario"],
                available_scenarios=sorted(p["reports"]), assignment=report["assignment"],
                counts=counts, exclusions=report["exclusions"], gaps=report["gaps"],
                no_member=outside, withheld_reason=report["withheld_reason"],
                assessment_sources=_sources(p, report), source_versions=q["source_versions"])


def _match(left, right, spec):
    from ...observations.definitions import EDITION
    from ...observations.storage import text

    require(isinstance(spec, Mapping) and set(SIDES) <= set(spec) <= {*SIDES, "scope_correspondence"},
            "Supply left and right aliases and optionally a scope_correspondence")
    a, b = spec["left"], spec["right"]
    text(a, b)
    require(a in left["questions"] and b in right["questions"], "Unknown question alias")
    lq, rq = left["questions"][a], right["questions"][b]
    lr, rr = left["rosters"][a], right["rosters"][b]
    x, y = lq["payload"], rq["payload"]
    reasons, cautions = [], []
    result = dict(left=a, right=b, reasons=reasons, cautions=cautions)
    if "scope_correspondence" in spec:
        note = spec["scope_correspondence"]
        require(isinstance(note, Mapping) and set(note) == {*SIDES, "common_scope", "basis"},
                "Document both recorded scopes, their common_scope and the basis for correspondence")
        text(*note.values())
        require((note["left"], note["right"]) == (x["scope"], y["scope"]),
                "Scope correspondence must cite the exact measured scopes")
        result["scope_correspondence"] = dict(sorted(note.items()))
        cautions.append("Scope correspondence is a supplied judgment. " + note["basis"])
    elif x["scope"] != y["scope"]:
        reasons.append("Measurement scopes differ without documented correspondence.")
    for key in FIELDS:
        if x[key] != y[key]:
            reasons.append(f"Different measurement {key}.")
    if any(p["methodology"] != EDITION for p in (x, y)):
        reasons.append("Only Edition 5 recording definitions are supported.")
    if any(p["family_id"] is not None or p["feature_id"] == "family_membership" for p in (x, y)):
        reasons.append("Family membership is event-local. A local name cannot establish family identity.")
    for kind, first, second in (("collection", left, right), ("roster", lr, rr), ("measurement", lq, rq)):
        if first["method"] != second["method"]:
            reasons.append(f"Different {kind} method versions.")
    if left["rules"][x["feature_id"]]["definition"] != right["rules"][y["feature_id"]]["definition"]:
        reasons.append("Different recording rule definitions.")
    # Local revision numbers identify records. Withholding limits use of a
    # result even when the underlying proposition and counting rules match.
    for key in sorted(x["policy"].keys() - {"withheld_reason"}):
        if x["policy"][key] != y["policy"][key]:
            reasons.append(f"Different counting or eligibility policy for {key}.")
    for label, one, two in zip(("declared target roles or eligibility requirements",
                                "bound participant roles, regions, sides or state scope"),
                               _roles(lr["payload"]), _roles(rr["payload"])):
        if one and two and one != two:
            reasons.append(f"Different {label}.")
        elif bool(one) != bool(two):
            cautions.append(f"Only one side supplies {label}.")

    coverage = result["coverage"] = {
        "left": _coverage("left", left, a, cautions),
        "right": _coverage("right", right, b, cautions)}
    first, second = coverage["left"], coverage["right"]
    if any(first["counts"][k] != second["counts"][k] for k in
           ("coverage", "evidence_coverage", "inspection_completion")):
        cautions.append("Resolution, inspection or evidence coverage differs between events.")
    if any(first[k] != second[k] for k in ("source_versions", "assessment_sources")):
        cautions.append("Source records or assessed evidence volumes differ. Check selection and views.")
    if first["counts"]["eligible"] != second["counts"]["eligible"]:
        cautions.append("Eligible counts differ. Preserve both denominators.")
    result["status"] = "blocked" if reasons else "comparable"
    result["prevalence_available"] = not reasons and all(
        not c["withheld_reason"] and c["counts"]["eligible"] > 0 for c in coverage.values())
    return result


def align(left, right, matches):
    """Return a detached pair with a decision for each explicitly named match."""
    from ...observations.storage import text

    require(isinstance(matches, Mapping) and matches, "Supply a nonempty mapping of named matches")
    text(*matches)
    left, right = snapshot(left), snapshot(right)
    require(left["event_id"] != right["event_id"], "Choose two distinct events")
    try:
        aligned = {name: _match(left, right, matches[name]) for name in sorted(matches)}
    except (KeyError, AttributeError, TypeError, IndexError) as exc:
        raise ValueError("Malformed question or match specification") from exc
    return dict(left=left, right=right, matches=aligned, limitations=_events(left, right))
