"""Local D61–D62 and D77–D78 checks. No publication or acceptance policy."""

from collections import Counter, defaultdict
from statistics import mean, pstdev

from .. import observations as obs
from ..observations.storage import text
from .measurements import SIDES, choice, fields, flag, number


def count_positions(rows, *, event_id, state_id):
    """D77. Tally a declared set of positions for *one* question in one state.

    Rows carry canonical position IDs reconciled across views. Provide an
    assembly_id only for an established physical connection. An arrangement
    is a separate grouping. A hidden opportunity requires its own row.
    Working closure counts are conditional on visible positions, never a
    claim about a concealed row or about the entire event.
    """
    text(event_id, state_id)
    if not isinstance(rows, list):
        raise ValueError("Supply positions for the declared scope")
    by_position, locations = defaultdict(list), {}
    for r in rows:
        fields(r, ("event_id", "state_id", "appearance_id", "component_id", "side", "location",
                   "position_id", "visible", "function"), ("arrangement_id", "assembly_id",
                                                          "connected", "negative_coverage"))
        if (r["event_id"], r["state_id"]) != (event_id, state_id):
            raise ValueError("Keep different events and states separate")
        text(r["appearance_id"], r["component_id"], r["location"], r["position_id"])
        for k in ("assembly_id", "arrangement_id", "negative_coverage"):
            if k in r:
                text(r[k])
        if ("assembly_id" in r) != flag(r.get("connected", False)):
            raise ValueError("Count an assembly only for an established connection")
        choice(r["side"], SIDES - {"unspecified", "both"})
        status = choice(r["function"], obs.STATUSES)
        if not flag(r["visible"]) and status in {"present", "absent"}:
            raise ValueError("Hidden position cannot establish function")
        if (status == "absent") != ("negative_coverage" in r):
            raise ValueError("Require inspected coverage only for a negative")
        place = (r["appearance_id"], r["component_id"], r["side"], r["location"])
        if locations.setdefault(place, r["position_id"]) != r["position_id"]:
            raise ValueError("Reconcile repeated location under different identifiers")
        by_position[r["appearance_id"], r["position_id"]].append(r)
    outcomes = Counter()
    appearances, arrangements, assemblies = set(), set(), set()
    for (look, position), group in by_position.items():
        for key in ("component_id", "side", "location", "arrangement_id", "assembly_id"):
            if len({r[key] for r in group if key in r}) > 1:
                raise ValueError(f"Reconcile {key} for {position}")
        visible = [r for r in group if r["visible"]]
        if not visible:
            outcomes["hidden"] += 1
            continue
        appearances.add(look)
        for r in visible:
            if "arrangement_id" in r:
                arrangements.add((look, r["component_id"], r["arrangement_id"]))
            if "assembly_id" in r:
                assemblies.add((look, r["assembly_id"]))
        answers = {r["function"] for r in visible}
        if "not_applicable" in answers and len(answers) > 1:
            raise ValueError("Reconcile disputed position eligibility")
        if "conflicting" in answers or {"present", "absent"} <= answers:
            outcomes["conflicting"] += 1
        else:
            outcomes[next((s for s in ("present", "absent", "not_applicable", "indeterminate",
                                       "not_observable", "not_examined") if s in answers))] += 1
    n = len(by_position) - outcomes["hidden"] - outcomes["not_applicable"]
    p, a = outcomes["present"], outcomes["absent"]
    return dict(event_id=event_id, state_id=state_id, looks_with_visible_positions=len(appearances),
                visible_positions=len(by_position) - outcomes["hidden"],
                visible_arrangements=len(arrangements), established_assemblies=len(assemblies),
                hidden=outcomes["hidden"], excluded=outcomes["not_applicable"],
                by_status={s: outcomes[s] for s in obs.STATUSES},
                eligible_visible=n, present=p, absent=a, unresolved=n-p-a,
                conditional_bounds=[p / n, (n-a) / n] if n else None)


def compare_readings(rows, *, unit, tolerance, rationale):
    """Descriptive paired checks on one declared measurement and opportunity list.

    D62. Caller supplies the research tolerance in the original units, an
    independent reference if available, conditions and assignment checks.
    Keep repeated-reader, different-reader and model comparisons separate.
    A condition can encode camera, layering, source or another stratum.
    These diagnostics cannot establish independence or authorize acceptance.
    """
    text(unit, rationale)
    if number(tolerance) < 0 or not isinstance(rows, list):
        raise ValueError("Supply nonnegative tolerance and a list of opportunities")
    seen, groups = set(), defaultdict(list)
    for r in rows:
        fields(r, ("id", "unit", "condition", "examined", "visible", "reference", "estimate",
                   "matched_endpoints", "reason"))
        text(r["id"], r["condition"], r["reason"])
        if r["unit"] != unit or r["id"] in seen:
            raise ValueError("Use unique matched opportunities in the declared units")
        seen.add(r["id"])
        for k in ("reference", "estimate"):
            if r[k] is not None:
                number(r[k])
        for k in ("examined", "visible", "matched_endpoints"):
            flag(r[k])
        if not r["examined"] and (r["visible"] or r["estimate"] is not None):
            raise ValueError("An unexamined opportunity has no estimate or visibility check")
        groups[r["condition"]].append(r)

    def summary(group):
        valid = [r for r in group if r["estimate"] is not None and r["matched_endpoints"] and r["visible"]]
        paired = [r for r in valid if r["reference"] is not None]
        valid_ids = {r["id"] for r in valid}
        differences = {r["id"]: number(r["estimate"] - r["reference"]) for r in paired}
        errors = list(differences.values())
        return dict(eligible=len(group), examined=sum(r["examined"] for r in group),
                    visible=sum(r["visible"] for r in group), measurable=len(valid),
                    coverage=len(valid) / len(group) if group else None,
                    invalid_estimates=[r["id"] for r in group
                                       if r["estimate"] is not None and r["id"] not in valid_ids],
                    unresolved={r["id"]: r["reason"] for r in group if r["id"] not in differences},
                    paired=len(errors), differences=differences, bias=mean(errors) if errors else None,
                    spread=pstdev(errors) if errors else None,
                    mean_absolute_error=mean(map(abs, errors)) if errors else None,
                    max_absolute_error=max(map(abs, errors), default=None),
                    within_tolerance=sum(abs(v) <= tolerance for v in errors))
    return dict(unit=unit, tolerance=tolerance, rationale=rationale, overall=summary(rows),
                by_condition={k: summary(v) for k, v in sorted(groups.items())})


def check_identifications(roster, proposals):
    """D78 discrepancy list for a supplied, reconciled inspection roster.

    Key a single scoped proposition at each identification level by a unique
    opportunity ID. Include even the regions with no suggestions. The caller
    aligns proposals to the independent inventory, including unmatched ones.
    A missing proposal is an omission or a gap, never an observed negative.
    D62 numeric agreement is evaluated separately by compare_readings().
    """
    levels = ("detection", "attribution", "geometry", "movement", "construction", "function")
    if not isinstance(roster, list) or not isinstance(proposals, list):
        raise ValueError("Supply separate reference opportunities and proposals")
    reference, attempts = {}, defaultdict(list)
    for is_reference, collection in ((True, roster), (False, proposals)):
        for row in collection:
            fields(row, ("id", "level", "status"), ("value",))
            text(row["id"])
            choice(row["level"], levels)
            choice(row["status"], obs.STATUSES)
            if "value" in row:
                text(row["value"])
                if row["status"] != "present":
                    raise ValueError("Only present readings may have a value")
            if is_reference:
                if row["id"] in reference:
                    raise ValueError("Duplicate reference opportunity")
                reference[row["id"]] = row
            else:
                attempts[row["id"]].append(row)
    results = {level: dict(eligible=0, excluded=0, resolved_reference=0,
                           proposed=0, discrepancies={}) for level in levels}
    for key in sorted(reference.keys() | attempts.keys()):
        ref, drafts = reference.get(key), attempts[key]
        level = (ref or drafts[0])["level"]
        if any(d["level"] != level for d in drafts):
            raise ValueError("Mismatched identification level")
        group = results[level]
        group["proposed"] += len(drafts)
        issues = []
        if len(drafts) > 1:
            issues.append("duplicate")
        if ref is None:
            issues.append("unmatched proposal")
        elif ref["status"] == "not_applicable":
            group["excluded"] += 1
            if any(d["status"] != "not_applicable" for d in drafts):
                issues.append("eligibility mismatch")
        else:
            group["eligible"] += 1
            expected = ref["status"]
            resolved = expected in {"present", "absent"}
            group["resolved_reference"] += int(resolved)
            if not drafts:
                issues.append("omission" if expected == "present" else "inspection gap")
            for draft in drafts:
                status = draft["status"]
                if status == "not_applicable":
                    issues.append("eligibility mismatch")
                elif status not in {"present", "absent"}:
                    issues.append("withheld")
                elif not resolved:
                    issues.append("reference unresolved")
                elif expected != status:
                    issues.append("false absence" if status == "absent" else "false presence")
                elif ref.get("value") != draft.get("value"):
                    issues.append("different identification")
        if issues:
            group["discrepancies"][key] = list(dict.fromkeys(issues))
    return results
