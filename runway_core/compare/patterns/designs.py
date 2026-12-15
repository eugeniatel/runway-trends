"""Compare one aligned characteristic across event-local base and variant plans."""

from ... import families
from ...observations.storage import text
from ...styling.checks import fields, names
from . import CASES, SIDES


def _local(data, plan, trait):
    if not isinstance(plan, dict) or not plan:
        raise ValueError("Name the local bases and eligible variant measurements")
    memberships = sorted(plan)
    for variants in plan.values():
        memberships.extend(names(variants))
    spec = dict(kind="families", memberships=memberships, groupings={"selected": plan}, trait=trait)
    result, = families.analyze(data, spec)["results"]
    if result["summary"]["unit"] != result["summary"]["evidence"][trait]["unit"]:
        raise ValueError("Use compatible direct target units for the trait and memberships")
    return result


def _pointers(row, group):
    """Phase 6's top pointers answer membership. Here the question is the trait."""
    cases = {key: set() for key in CASES}
    cases["unresolved"].update(row["unresolved"])
    base = row["request"]["memberships"][0]
    looks = {m["unit_id"]: m["appearance_id"] for m in row["summary"]["evidence"][base]["members"]}
    cases["unresolved"].update(looks[u] for u in group.get("unassigned", []))
    for design in group.get("designs", {}).values():
        if group.get("withheld_reason") or design["overlaps"] or design["variant_without_supported_base"]:
            cases["unresolved"].update(design["appearances"])
            continue
        cases["unresolved"].update(looks[u] for u in design["unresolved"])
        for execution in design["variants"].values():
            if execution["status"] == "not_applicable":
                continue
            role = {"present": "support", "absent": "counterexamples"}.get(
                execution["status"], "unresolved")
            cases[role].update(execution["appearances"])
    return cases


def designs(pair, request, aliases):
    fields(request, ("kind", "trait", "mode", "reference", "alignment", "alternative", *SIDES),
           ("purpose",))
    text(request["reference"], request["alignment"], request["alternative"])
    mode = request["mode"]
    if mode not in ("any", "all"):
        raise ValueError("Choose any or all eligible variants per supported base")
    within, cases = {}, {key: {} for key in CASES}
    summary = dict(unit="supported named base design", mode=mode, reference=request["reference"])
    for side in SIDES:
        trait = aliases[side][request["trait"]]
        row = within[side] = _local(pair[side], request[side], trait)
        group = row["summary"]["groupings"]["selected"]
        summary[side] = group.get("prevalence", {}).get(mode)
        for key, looks in _pointers(row, group).items():
            cases[key][side] = sorted(looks)
    limits = [
        "Plans are local hypotheses. The common reference describes the trait comparison. "
        "Matching labels cannot establish a common base, variant or physical item.",
        "Rates condition on supported named bases under each plan. Membership or eligibility changes "
        "require separate estimates. Appearance pointers concern executions and gaps.",
        "A styling difference alone cannot establish an additional manufactured design.",
    ]
    return within, summary, cases, limits
