"""Project the selected Phase 5 members onto appearance positions."""

from collections import defaultdict

from .orders import digest, label

PRESENT, ABSENT, EXCLUDED = "present", "absent", "not_applicable"
RESOLVED = (PRESENT, ABSENT)
UNKNOWN = ("not_examined", "not_observable", "indeterminate", "conflicting")
MISSING = "missing_position"


def _trace(event, row, item):
    from ..dependencies import observation

    trace = {k: item[k] for k in (
        "slot_id", "target_id", "entity_id", "subject_id", "owner_id", "participants",
        "region", "side", "state_id", "source", "status", "trait_status", "exclusion",
        "adequate", "inspected", "missing", "uncertainty", "alternatives") if k in item}
    trace["eligibility"] = row["eligibility"]
    if row["revision_id"] is not None:
        trace["observation"] = observation(event, row["revision_id"])
    if not item["exclusion"] and row["source"] == "adjudication":
        if (row["stage"] != "adjudication" or row.get("origin") != "human"
                or not row["revision_id"] or not row["review_pins"]):
            raise ValueError("Expected a reviewed human adjudication")
        trace.update(evidence=row["evidence"], value=row["value"],
                     reviews=[observation(event, r) for r in row["review_pins"]])
    return trace


def _quantity(pairs, members, spec):
    from ..values import interpret

    eligible = [m for m in members if m["description_status"] != EXCLUDED]
    if len(eligible) != 1 or eligible[0]["description_status"] != PRESENT:
        return None, "Need one resolved positive member at the requested grain"
    values = set()
    for item, row in pairs:
        if item["exclusion"]:
            continue
        if row["source"] != "adjudication" or row["status"] != PRESENT or row.get("uncertainty"):
            return None, "Unresolved constituent"
        answer = interpret(row)
        q = answer.quantity
        if (answer.partial or answer.unsupported or q is None
                or (q.dimension, q.unit) != (spec["dimension"], spec["unit"])):
            return None, "Incompatible or partial measurement"
        values.add(q.amount)
    if len(values) != 1:
        return None, "No unique comparable quantity"
    # A decimal string preserves source precision without nonfinite floats.
    return str(values.pop()), None


def project(dataset, alias, numeric=None):
    q = dataset["questions"][alias]
    pin, payload, selected = q["pin"], q["payload"], q["scenario"]
    if (q["current"] is not True or payload["stage"] != "adjudication"
            or digest(dict(pin=pin, payload=payload, scenario=selected))
            != dataset["orders"]["questions"].get(alias)):
        raise ValueError("Question differs from the current selected adjudicated measurement")
    report = payload["reports"][selected]
    inputs = {row["slot_id"]: row for row in payload["inputs"]}
    opportunities = {item["slot_id"]: item for item in report["opportunities"]}
    groups = defaultdict(list)
    for member in report["members"]:
        groups[member["appearance_id"]].append(member)
    withheld = report["withheld_reason"] or payload["policy"]["withheld_reason"]
    reason = withheld
    if payload["basis"] != "visual":
        reason = "A source claim cannot establish visible sequence membership"
    elif numeric is not None:
        if not isinstance(numeric, dict) or set(numeric) != {"dimension", "unit", "comparability", "precision"}:
            raise ValueError("Specify dimension, unit, comparability and precision for each progression")
        for field in numeric.values():
            label(field)
        if (payload["policy"]["value_kind"] != "numeric" or payload["policy"]["rollup"] != "direct"
                or withheld != "No prevalence test for numeric answers."):
            reason = "Need a direct numeric measurement under a supported rule"
        else:
            reason = None
    elif payload["unit"] != "appearance":
        reason = "Need appearance members for binary sequence analysis"
    cases = {}
    for look in dataset["appearances"]:
        members = groups.get(look, [])
        slots = [slot for m in members for slot in m["slots"]]
        pairs = [(opportunities[slot], inputs[slot]) for slot in slots]
        case = dict(members=[{k: m[k] for k in ("unit_id", "semantic_key", "slots",
                                                "description_status", "status", "missing")}
                             for m in members],
                    slots=[_trace(dataset["event_id"], row, item) for item, row in pairs])
        if reason:
            case.update(status="withheld")
        elif numeric is not None:
            amount, issue = _quantity(pairs, members, numeric)
            case.update(amount=amount, limitation=issue,
                        status="measured" if amount is not None else "unresolved")
        elif len(members) != 1:
            raise ValueError("Expected exactly one Phase 5 appearance member per look")
        else:
            case.update(status=members[0]["status"])
        cases[look] = case
    definition = {k: payload[k] for k in ("question", "feature_id", "rule_revision", "methodology",
                   "scope", "level", "unit", "value", "qualifier", "family_id", "basis", "policy")}
    return dict(pin=pin, scenario=selected, definition=definition, cases=cases,
                assignment=report["assignment"], alternatives=sorted(payload["reports"]),
                exclusions=report["exclusions"], gaps=report["gaps"], coverage=report["counts"],
                prevalence_withheld=withheld, withheld_reason=reason, progression=numeric)


def assignments(spec, binary, measures):
    """Assign a cell once, before generating any pairs, counts, gaps or splits."""
    updates = spec.get("assignments", {})
    if not isinstance(updates, dict) or set(updates) - set(binary):
        raise ValueError("Assignments require eligible binary questions")
    table = {}
    for key in binary:
        cases = measures[key]["cases"]
        states = {a: case["status"] for a, case in cases.items()}
        overrides = updates.get(key, {})
        if not isinstance(overrides, dict):
            raise ValueError("Expected assignments by appearance")
        for look, status in overrides.items():
            if status not in RESOLVED or states.get(look) not in UNKNOWN:
                raise ValueError("Only unresolved eligible appearances can receive hypothetical states")
            states[look] = status
        table[key] = states
    return table
