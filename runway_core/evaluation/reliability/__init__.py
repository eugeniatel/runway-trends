"""D42/D178 operator summaries on an explicit migrated work connection.

    from runway_core import dependencies
    from runway_core.evaluation import reliability

    pin = dependencies.measurement("E", saved_audit_revision, kind="audit")
    result = reliability.summarize(db, "E", [pin], {})
    task = result["audits"][0]
    scores, coverage = task["scores"], task["coverage"]

Supply one current save_audit pin per prediction lock. Use {} for a
descriptive replay or {"allocation": allocation} for a matching design.allocate
record. Matching the frozen assignments checks consistency only. No supplied
flag, seed or inclusion probability establishes independent sampling, a
stable trial population or accurate adjudication. Audit inference stays
withheld. The separate single-question planning tools take no audit records::

    reliability.binomial_lower(12, 12)["lower"]
    reliability.binomial_lower(299, 299)["lower"]
    reliability.finite_zero_error(62, 32)["first_ruled_out"]

Each audit retains Phase 5 draft/reference scores, by_group breakdowns,
individual inputs and review discrepancies. strata partitions those units
jointly by declared condition, cited sources and visibility. Join references
and predictions to their inputs by slot ID. No labor or rates are additive
across breakdowns. The record is for the operator only, never a blind packet.
"""

from collections import Counter, defaultdict

from ... import dependencies, measurement
from ...collection import _check_database, _detail
from ...measurement.audit import _reference
from ...measurement.scoring import score
from ...observations.storage import atomic, dump, text
from ...synthesis.replay import digest, distinct_ids, snapshot
from ...visual.adapters import fields
from .limits import binomial_lower, finite_zero_error

__all__ = ["summarize", "binomial_lower", "finite_zero_error"]


def _coverage(scores):
    """Use the actual accuracy or measurement denominator for this procedure."""
    n = scores["eligible"]
    if scores["kind"] == "binary":
        scored = sum(scores[k] for k in ("true_positive", "true_negative", "false_positive",
                                         "contradicted_absences"))
    else:
        scored = scores["paired"]
    return dict(eligible=n, scored=scored, unscored=n - scored,
                scoring_coverage=scored / n if n else None,
                unresolved_references=n - scores["resolved_references"],
                reference_coverage=scores["reference_coverage"],
                evidence_coverage=scores["evidence_coverage"],
                inspection_completion=scores["inspection_completion"],
                draft_answer_coverage=scores["draft_answer_coverage"])


def _conditions(slots, rows):
    # Multiple citations describe one unit. Empty arrays mean no citation.
    evidence = [e for slot in slots for e in rows[slot]["evidence"]]
    return dict(sources=sorted({e["source_id"] for e in evidence}),
                visibility=sorted({e["visibility"] for e in evidence}))


def _strata(plan, frozen, audit):
    draft = {r["slot_id"]: r for r in frozen["inputs"]}
    adjudicated = {r["slot_id"]: r for r in audit["inputs"]["references"]}
    groups, work = {}, {}
    for key, ref in audit["references"].items():
        record = audit["workload"][key]
        labels = dict(condition=record.get("condition"),
                      prediction=_conditions(ref["slots"], draft),
                      reference=_conditions(ref["slots"], adjudicated))
        group = groups.setdefault(dump(labels), dict(**labels, unit_ids=[], excluded=[]))
        if ref["status"] == "not_applicable":
            group["excluded"].append(key)
        else:
            group["unit_ids"].append(key)
            status = "indeterminate" if ref["decision"] == "unscorable" else ref["status"]
            work[key] = _reference(status, record)
    for group in groups.values():
        scores = score(plan, frozen, group["unit_ids"], work, audit["references"], audit["comparisons"])
        group.update(scores=scores, coverage=_coverage(scores))
    return list(groups.values())


def _check_allocation(allocation, event_id, plan):
    if not isinstance(allocation, dict) or allocation.get("event_id", event_id) != event_id:
        raise ValueError("Expected an allocation for this event")
    text(allocation.get("frame_hash"))
    if "frame" in allocation and digest(allocation["frame"]) != allocation["frame_hash"]:
        raise ValueError("Allocation frame hash mismatch")
    if (any(dump(allocation.get(key)) != dump(plan[key]) for key in ("selection", "assignments"))
            or any(key in allocation and dump(allocation[key]) != dump(plan[key])
                   for key in ("unseen_designs", "whole_sequences"))):
        raise ValueError("Allocation differs from the frozen split")
    groups = allocation.get("groups")
    probabilities = allocation.get("inclusion_probabilities")
    assignments = plan["assignments"]
    if (not isinstance(groups, list) or not isinstance(probabilities, dict)
            or probabilities.keys() != assignments.keys()):
        raise ValueError("Expected groups and blind inclusion probabilities for the frozen frame")
    seen = set()
    distinct_ids([g["group_id"] for g in groups])
    for group in groups:
        members = distinct_ids(group["appearances"])
        if (not members or members & seen or not members <= assignments.keys()
                or {assignments[k]["split"] for k in members} != {group["split"]}):
            raise ValueError("Allocation groups must respect the frozen partition")
        seen.update(members)
    if seen != assignments.keys():
        raise ValueError("Incomplete allocation groups")
    # Check the marginal blind probabilities for the declared group draw.
    # Matching these numbers cannot establish that a random draw took place.
    blind = sum(g["split"] == "blind" for g in groups)
    eligible = sum(not g.get("reasons") for g in groups)
    if not 0 < blind <= eligible:
        raise ValueError("Invalid blind draw size")
    for group in groups:
        if group.get("reasons") and group["split"] != "development":
            raise ValueError("Ineligible group outside development")
        expected = None if plan["selection"] == "targeted" else (
            0 if group.get("reasons") else blind / eligible)
        if any(type(probabilities[k]) is bool or probabilities[k] != expected
               for k in group["appearances"]):
            raise ValueError("Inconsistent blind inclusion probabilities")


def _dependence(plan, frozen, allocation):
    """Identify observable links. Their absence is no proof of independence."""
    sample = set(frozen["appearances"])
    links = defaultdict(set)
    for look in sample:
        item = plan["assignments"][look]
        if item.get("family_id"):
            links["family", item["family_id"]].add(look)
        for capture in item["captures"]:
            links["capture", capture].add(look)
    for view in plan["views"]:
        if (view["status"] == "matched" and view["appearance_id"] in sample
                and view["sequence_id"]):
            links["capture_sequence", view["sequence_id"]].add(view["appearance_id"])
    for key, members in (plan["whole_sequences"] or {}).items():
        links["sequence", key].update(sample.intersection(members))
    if allocation:
        for group in allocation["groups"]:
            links["allocation", group["group_id"]].update(sample.intersection(group["appearances"]))
    counts = Counter(answer["appearance_id"] for answer in frozen["answers"].values())
    return dict(repeated_appearances=sorted(k for k, count in counts.items() if count > 1),
                shared_groups=[dict(kind=k, id=i, appearances=sorted(looks))
                               for (k, i), looks in sorted(links.items()) if len(looks) > 1])


def _uncertainty(audit, coverage, dependence, allocation):
    reasons = ["unverified_sampling" if allocation else "no_sampling_design"]
    if audit["partition"] != "blind":
        reasons.append("calibration")
    if audit["selection"] == "targeted":
        reasons.append("targeted")
    if any(dependence.values()):
        reasons.append("clustered")
    if not coverage["eligible"]:
        reasons.append("empty")
    if coverage["unresolved_references"]:
        reasons.append("unresolved_references")
    if (coverage["unscored"] or audit["eligibility_disagreements"] or audit["skipped_slots"]
            or audit["unlinked_blind_revisions"]):
        reasons.append("incomplete")
    if audit["scores"]["kind"] != "binary":
        reasons.append("nonbinary_question")
    if audit["unit"] != "appearance":
        reasons.append("unit_is_not_a_look")
    return dict(status="withheld", source_of_variation=None, bound=None, reasons=reasons)


def _replay(db, event_id, pin, design):
    dependencies._revision(pin, event_id, "measurement", "audit")
    saved = _detail(db, pin)
    predictions = _detail(db, saved["parent_pin"])
    split = _detail(db, predictions["parent_pin"])
    plan, frozen = split["payload"], predictions["payload"]
    if (saved["parent_pin"]["kind"] != "predictions" or split["kind"] != "split"
            or split["parent_pin"] != dependencies.population(event_id, frozen["roster_revision"])
            or any(frozen[key] != plan[key] for key in ("procedure", "method", "selection"))
            or frozen["appearances"] != sorted(k for k, v in plan["assignments"].items()
                                                if v["split"] == frozen["partition"])):
        raise ValueError("Inconsistent frozen task or partition")
    if any(row["origin"] not in ("machine", "software") for row in frozen["inputs"]
           if row["source"] in ("draft", "invalid_answer")):
        raise ValueError("Only machine or software drafts may be scored")
    if "allocation" in design:
        _check_allocation(design["allocation"], event_id, plan)
    audit = measurement.audit(db, event_id, predictions["revision"], workload=saved["payload"]["workload"])
    if dump(audit) != dump(saved["payload"]):
        raise ValueError("Saved audit differs from the current Phase 5 replay")
    coverage = _coverage(audit["scores"])
    dependence = _dependence(plan, frozen, design.get("allocation"))
    sample = set(frozen["appearances"])
    audit.update(pin=pin, prediction_pin=predictions["pin"], split_pin=split["pin"],
                 roster_pin=split["parent_pin"], method_version=saved["method"],
                 reference_pins=saved["observation_pins"], draft_pins=predictions["observation_pins"],
                 feature_id=plan["feature_id"], appearances=frozen["appearances"],
                 matched_views=[view for view in plan["views"] if view["status"] == "matched"
                                and view["appearance_id"] in sample],
                 draft_inputs=frozen["inputs"], coverage=coverage, dependence=dependence,
                 strata=_strata(plan, frozen, audit),
                 uncertainty=_uncertainty(audit, coverage, dependence, design.get("allocation")))
    return audit


def _work(audits):
    looks, batches = Counter(), Counter()
    for audit in audits:
        looks.update(audit["appearances"])
        batches.update({w["batch"] for w in audit["workload"].values() if "batch" in w})
    return dict(totals=audits[0]["labor"] if len(audits) == 1 else None,
                shared_appearances=sorted(k for k, count in looks.items() if count > 1),
                shared_batches=sorted(k for k, count in batches.items() if count > 1),
                basis="Each audit reports supplied case minutes. Shared sessions cannot be "
                      "reconstructed from batch names, so cross-task totals are withheld.")


@atomic
def summarize(db, event_id, audit_pins, design):
    """Recompute each task in the caller's SQLite snapshot. No writes or repinning."""
    text(event_id)
    audit_pins, design = snapshot(audit_pins), snapshot(design)
    if not isinstance(audit_pins, list) or not audit_pins:
        raise ValueError("Supply a nonempty list of typed audit pins")
    fields(design, set(), {"allocation"})
    _check_database(db)
    audits, seen = [], set()
    for pin in audit_pins:
        try:
            audit = _replay(db, event_id, pin, design)
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError("Malformed audit dependency or allocation") from exc
        if audit["predictions_revision"] in seen:
            raise ValueError("Supply only one audit per prediction lock")
        seen.add(audit["predictions_revision"])
        audits.append(audit)
    return dict(event_id=event_id, status="rehearsal", audit_pins=audit_pins, design=design,
                audits=audits, human_work=_work(audits),
                limitations=[
                    "Operator use only. Scores compare frozen drafts with supplied references.",
                    "Coverage and errors apply to each task's declared opportunities. Additional "
                    "discoveries need separate reconciliation. No independent human scoring.",
                    "D44 reference count ranges cover unresolved classifications only.",
                    "Exposure, sampling, reference accuracy and effort remain unverified. "
                    "Neither independent trials nor a random audit of a fully frozen frame is established.",
                    "No pooled performance, automatic acceptance, stability or wider inference."])
