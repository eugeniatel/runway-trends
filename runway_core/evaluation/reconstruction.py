"""D178 operator rehearsal from a locked collection draft, never a reviewer packet.

Before reference review, set protocol["comparison"] to the output of
appearance_protocol(draft, ["open"], sequence=True) and freeze_findings.
Pass external comparison records to compare_findings with that run ID.
Their origins, method declarations and independence remain unverified.
"""

from . import comparison
from .comparison.readings import TOTALS, recount, validate_rows
from .findings import recheck_findings
from ..sequence.orders import scenario
from ..synthesis.assessment import report
from ..synthesis.replay import digest, distinct_ids, snapshot

__all__ = ["appearance_protocol", "compare_findings"]


def _supported(draft, alias, module, kind):
    for finding in draft["results"]:
        if (finding["status"] != "bounded_draft" or finding["replay"]["status"] != "matched"
                or finding["replay"]["issues"] or alias not in finding["question_ids"]):
            continue
        row = draft["request"]["results"][finding["index"]]
        if row["id"] == finding["source_id"] and (row["module"], row["kind"]) == (module, kind):
            yield row


def _order(draft, alias, observations, trace):
    for row in _supported(draft, alias, "sequence", "presentation_sequence"):
        for walk in row["summary"]["scenarios"]:
            if walk["kind"] != "reconciled" or walk["withheld_reason"] or walk["assignments"]:
                continue
            checked = scenario(dict(kind="reconciled", name=walk["name"]), draft["context"]["orders"])
            order = walk["positions"]
            spans = walk["spans"]
            if (checked["positions"] != order or distinct_ids(order) != observations.keys()
                    or len(spans) != 1 or spans[0]["positions"] != order
                    or spans[0]["states"].get(alias) != [observations[a] for a in order]):
                raise ValueError("Sequence differs from the reconciled measurement ledger")
            trace["sequence"] = dict(result=row["id"], name=walk["name"], pins=checked["pins"])
            return order
    raise ValueError(f"{alias}: need a complete reconciled sequence finding")


def _scope(draft, alias, sequence, run_id):
    context = draft["context"]
    q = context["questions"][alias]
    data, selected = q["payload"], report(q)
    result = next(_supported(draft, alias, "composition", "prevalence"), None)
    if (result is None or q["current"] is not True or data["stage"] != "adjudication"
            or data["basis"] != "visual" or data["unit"] != "appearance"
            or any(cell["stage"] != "adjudication" for cell in data["inputs"])
            or selected["withheld_reason"] or data["policy"]["withheld_reason"]
            or not selected["counts"]["eligible"]):
        raise ValueError(f"{alias}: need supported visual appearance prevalence")
    members = selected["members"]
    observations = {m["appearance_id"]: m["status"] for m in members}
    validate_rows(observations)
    counts = {k: selected["counts"][k] for k in TOTALS}
    if (len(members) != len(observations) or sorted(observations) != context["appearances"]
            or any(m["appearance_id"] != m["unit_id"] for m in members)
            or counts != recount(observations.values(), None)["from_readings"]
            or result["summary"]["members"] != members or result["summary"]["counts"] != selected["counts"]):
        raise ValueError(f"{alias}: need one aligned member per registered appearance")

    # Bind the question and eligibility choices, keeping measured answers out of the protocol.
    definition = {k: data[k] for k in ("feature_id", "question", "scope", "level", "unit", "target_unit",
                  "value", "qualifier", "family_id", "basis", "policy", "methodology", "rule_revision")}
    definition.update(scenario=q["scenario"], assignment=selected["assignment"])
    trace = dict(source=run_id, draft_revision=draft["revision"], result=result["id"],
                 measurement=q["pin"], roster=q["parent_pin"], scenario=q["scenario"],
                 members={m["appearance_id"]: dict(slots=m["slots"], revisions=m["revisions"]) for m in members})
    included = {slot["slot_id"] for slot in selected["opportunities"] if not slot["exclusion"]}
    trace["views"] = {cell["slot_id"]: [{k: view[k] for k in ("revision_id", "source_id", "view_id",
                                                             "match_revision", "role")}
                                       for view in cell["evidence"]]
                      for cell in data["inputs"] if cell["source"] == "adjudication" and cell["slot_id"] in included}
    identity = dict(unit="appearance", definition="appearance-v1:" + digest(definition))
    levels = ["observations", "counts"]
    scope = dict(identity, observations=observations, counts=counts, trace=trace, complete=levels)
    spec = dict(identity, levels=levels)
    if sequence:
        order = _order(draft, alias, observations, trace)
        spec["order"] = order
        levels.append("positions")
        scope.update(order=order, positions=[observations[a] for a in order])
    return spec, scope


def _project(draft, questions, sequence, run_id=None):
    aliases = distinct_ids(questions)
    if (not isinstance(draft, dict) or not isinstance(draft.get("context"), dict)
            or not isinstance(draft["context"].get("questions"), dict)):
        raise ValueError("Need a verified collection draft")
    context = draft["context"]
    if (type(sequence) is not bool or not aliases or aliases - context["questions"].keys()
            or draft.get("revision") != digest({k: v for k, v in draft.items() if k != "revision"})):
        raise ValueError("Select named questions and a boolean sequence option on an intact draft")
    methods = {context["questions"][k]["method"] for k in aliases}
    if len(methods) != 1:
        raise ValueError("Different measurement methods")
    identity = dict(event_id=draft["event_id"], roster=context["appearances"], method=methods.pop())
    plan = dict(identity, matching="exact_ids", scopes={})
    frozen = dict(identity, scopes={})
    for alias in questions:
        plan["scopes"][alias], frozen["scopes"][alias] = _scope(draft, alias, sequence, run_id)
    return plan, frozen


def appearance_protocol(draft, questions, *, sequence=False):
    """Prepare a D178 comparison protocol for named Phase 6 prevalence findings."""
    return snapshot(_project(draft, questions, sequence)[0])


def compare_findings(db, run_id, adjudicated, independent=None):
    """Recheck the saved evidence and reconstruct only the exact locked comparison."""
    saved = recheck_findings(db, run_id)
    protocol = saved["protocol"].get("comparison", {})
    scopes = protocol.get("scopes")
    if not isinstance(scopes, dict) or not scopes or not all(isinstance(s, dict) for s in scopes.values()):
        raise ValueError("Need an appearance comparison protocol frozen with the draft")
    sequence = any("order" in spec for spec in scopes.values())
    expected, frozen = _project(saved["draft"], list(scopes), sequence, run_id)
    if expected != protocol:
        raise ValueError("Frozen comparison differs from the supported appearance protocol")
    return comparison.compare(frozen, adjudicated, independent, protocol)
