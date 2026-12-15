"""Rehearse D42/D62 value-specific scoring against independent-stream reference inputs.

The operator supplies audit effort and evidence adequacy for each frozen unit.
Reviewer identity, prior exposure, matching, completeness and effort cannot be
authenticated by this calculation. This is never an acceptance or validation step.
"""

from collections import Counter, defaultdict
from itertools import combinations

from research import benchmark

from .. import observations as obs
from ..observations.storage import atomic, dump, rows, text
from .counts import inputs, _report
from .procedures import answer, answers, pin_rows
from .scoring import compare, score
from .storage import append, require


def reference_inputs(db, event_id, frozen):
    roster = require(db, event_id, frozen["roster_revision"], "roster")
    looks = set(frozen["appearances"])
    refs = [s for s in inputs(db, event_id, roster) if s["appearance_id"] in looks]
    # Keep discoveries on unbound entities and reviewer disagreements visible.
    # No proposal, and no reference label by itself, can enlarge the frozen frame.
    reviews = rows(db, """SELECT r.appearance_id,r.entity_id,r.region,r.side,r.state_id,
        r.revision_id,r.status,h.author,h.origin,h.valid FROM obs_readings r
        JOIN obs_heads h USING(event_id,revision_id) WHERE r.event_id=? AND r.stage='blind'
        AND r.feature_id=? AND r.basis='visual' AND r.qualifier=? AND r.family_id IS ?
        ORDER BY r.revision_id""", (event_id, roster["feature_id"], roster["qualifier"], roster["family_id"]))
    blind = []
    for row in reviews:
        if row["appearance_id"] not in looks:
            continue
        item = obs.detail(db, event_id, row["revision_id"])
        row["valid"] = bool(row["valid"] and item["current"])
        for field in ("feature_id", "family_id", "basis", "qualifier", "rule_revision", "value",
                      "alternatives", "uncertainty", "missing", "negative_coverage", "method", "run_id"):
            row[field] = item[field]
        row["participants"] = [p["entity_id"] for p in item["participants"]]
        row["answer"] = answer(frozen["procedure"], row)
        blind.append(row)
    return dict(references=pin_rows(db, event_id, roster, refs), reviews=blind)


def _check_streams(db, event_id, frozen, data, reader_checks):
    reviews = {r["revision_id"]: r for r in data["reviews"]}
    # All tasks and superseded proposals count for the held-out look.
    proposers = {(look, author): first for look, author, first in db.execute("""
        SELECT r.appearance_id,h.author,min(r.revision_id)
        FROM obs_readings r JOIN obs_revisions h USING(event_id,revision_id)
        WHERE r.event_id=? AND r.stage='draft' GROUP BY r.appearance_id,h.author""", (event_id,))}
    matched, disagreements, comparisons = set(), [], []
    for review in reviews.values():
        if review["valid"] and review["origin"] != "human":
            raise ValueError("Blind references require explicit human origin")
    for row in data["references"]:
        if row["revision_id"] is None or row["source"] == "stale":
            continue
        if row["stage"] != "adjudication" or row["origin"] != "human":
            raise ValueError("Reference adjudication requires explicit human origin")
        proposed = proposers.get((row["appearance_id"], row["author"]))
        if proposed is not None and proposed < row["revision_id"]:
            raise ValueError("A draft contributor cannot adjudicate their own held-out appearance")
        if any(e["source_id"] not in frozen["evaluation_permissions"] for e in row["evidence"]):
            raise ValueError("Reference cites evidence outside the permitted packet")
        pins = row["review_pins"]
        if (not pins or any(i <= frozen["prior_revision"] or i not in reviews or not reviews[i]["valid"]
                            or reviews[i]["origin"] != "human" for i in pins)):
            raise ValueError("References require human adjudication of post-freeze blind readings only")
        matched.update(pins)
        disputed = False
        for first, second in combinations(pins, 2):
            left, right = reviews[first]["answer"], reviews[second]["answer"]
            comparison = compare(left, right, matched_endpoints=reader_checks.get(row["slot_id"]))
            different = (left["status"] != right["status"] or comparison["error"] == "different_value"
                         or comparison.get("variant_agreement") is False
                         or comparison.get("difference", 0) != 0)
            if comparison["error"] in ("unscorable", "incomparable"):
                different |= left["value"] != right["value"]
            comparisons.append(dict(first=first, second=second, disagreement=different,
                                    comparison=comparison))
            disputed |= different
        if disputed:
            disagreements.append(row["revision_id"])

    def scope(row):
        return tuple(row[k] for k in ("appearance_id", "entity_id", "region", "side", "state_id"))

    mapped = {scope(row) for row in data["references"]}
    unlinked = sorted(i for i, r in reviews.items() if i not in matched and r["valid"])
    return dict(disagreements=disagreements, reader_comparisons=comparisons,
                unlinked_blind_revisions=unlinked,
                outside_roster=[i for i in unlinked if scope(reviews[i]) not in mapped])


def _reference(status, work):
    fields = {"adequate_evidence", "audit_minutes", "owner_minutes"}
    optional = {"batch", "condition", "matched_endpoints", "reader_matched_endpoints", "route", "rationale"}
    if not isinstance(work, dict) or not fields <= set(work) or set(work) - fields - optional:
        raise ValueError("Supply adequacy, audit and owner minutes per unit")
    for key in ("matched_endpoints", "reader_matched_endpoints"):
        if key in work and type(work[key]) is not bool:
            raise ValueError("Declare endpoint comparability explicitly")
    if "route" in work or "rationale" in work:
        if work.get("route") not in ("resolve", "defer", "owner", "method", "audit"):
            raise ValueError("Unknown D43 route")
        text(work.get("rationale"))
    for key in ("batch", "condition"):
        if key in work:
            text(work[key])
    return benchmark.Reference(status, work["adequate_evidence"], work["audit_minutes"], work["owner_minutes"])


@atomic
def audit(db, event_id, predictions_revision, *, workload):
    """Preview a draft-vs-reference rehearsal. Workload is keyed by frozen unit ID.

    Each record requires adequate_evidence (boolean), audit_minutes and
    owner_minutes (separate, non-overlapping). Optional batch and condition
    identify shared decisions and declared evaluation conditions. A numeric
    comparison requires matched_endpoints=True. Reader pairs require a
    separate reader_matched_endpoints declaration. D43 routes (resolve, defer,
    owner, method or audit) require an operator rationale. No action is sent.
    """
    frozen = require(db, event_id, predictions_revision, "predictions")
    split_revision = db.execute("SELECT parent FROM measurement_snapshots WHERE revision=?",
                                (predictions_revision,)).fetchone()[0]
    plan = require(db, event_id, split_revision, "split")
    roster = require(db, event_id, frozen["roster_revision"], "roster")
    decisions = frozen["decisions"]
    if not isinstance(workload, dict) or set(workload) != set(decisions):
        raise ValueError("Declare work for every frozen unit, including omissions")
    data = reference_inputs(db, event_id, frozen)
    reader_checks = {slot: workload[k].get("reader_matched_endpoints")
                     for k, a in frozen["answers"].items() if isinstance(workload[k], dict)
                     for slot in a["slots"]}
    stream_check = _check_streams(db, event_id, frozen, data, reader_checks)
    report = _report(roster, data["references"], {})
    frame = [m for m in report["members"] if m["unit_id"] in decisions]
    reference_answers = answers(frozen["procedure"], frame, data["references"])
    if reference_answers.keys() != decisions.keys():
        raise ValueError("Reference units differ from the frozen roster")
    refs, errors, excluded, comparisons = {}, {}, [], {}
    source_sets = defaultdict(set)
    for item in data["references"]:
        source_sets[item["slot_id"]].update(e["source_id"] for e in item["evidence"])
    groups = {"condition": defaultdict(list), "reference_sources": defaultdict(list)}
    for member in frame:
        key = member["unit_id"]
        ref, prediction = reference_answers[key], frozen["answers"][key]
        if ref["slots"] != prediction["slots"]:
            raise ValueError("Reference opportunities differ from the frozen roster")
        status = ref["status"]
        if status == "not_applicable":
            excluded.append(key)
            status = "not_examined"
        if ref["decision"] == "unscorable":
            status = "indeterminate"
        refs[key] = _reference(status, workload[key])
        comparisons[key] = compare(prediction, ref, matched_endpoints=workload[key].get("matched_endpoints"))
        errors[key] = comparisons[key]["error"]
        groups["condition"][workload[key].get("condition", "unspecified")].append(key)
        sources = sorted(set().union(*(source_sets[s] for s in member["slots"])))
        groups["reference_sources"][dump(sources)].append(key)
    eligible_ids = [k for k in decisions if k not in excluded]

    def summarize(ids):
        return score(plan, frozen, [k for k in ids if k not in excluded], refs, reference_answers, comparisons)

    scores = summarize(eligible_ids)
    stratified = {axis: {label: summarize(ids) for label, ids in subgroups.items()}
                  for axis, subgroups in groups.items()}
    counts = Counter(errors[k] for k in eligible_ids)
    n = scores["eligible"]
    delta = scores["false_positive"] - scores["missed_positives"]
    # The point difference only describes resolved reference membership. No
    # estimate for the full sample if any reference or eligibility remains open.
    complete = (scores["kind"] == "binary" and n > 0 and n == scores["resolved_references"]
                and not excluded and not scores["unscorable_predictions"] and not counts["conflicting_variant"])
    labor = dict(cases=len(refs), batches=len({v["batch"] for v in workload.values() if "batch" in v}),
                 audit_minutes=sum(r.audit_minutes for r in refs.values()),
                 owner_minutes=sum(r.owner_minutes for r in refs.values()),
                 owner_cases=sum(r.owner_minutes > 0 for r in refs.values()))
    labor["total_minutes"] = labor["audit_minutes"] + labor["owner_minutes"]
    return dict(event_id=event_id, unit=roster["unit"], level=roster["level"], scope=roster["scope"],
                predictions_revision=predictions_revision, partition=frozen["partition"],
                rule_revision=roster["rule_revision"], inputs=data, **stream_check,
                procedure=frozen["procedure"], draft_procedure=frozen["draft_procedure"],
                selection=frozen["selection"], joint_split_revisions=frozen["joint_split_revisions"],
                members=report["members"], reference_counts=report["counts"], decisions=decisions,
                predictions=frozen["answers"], references=reference_answers, comparisons=comparisons,
                abstained=[k for k, d in decisions.items() if d == "abstain"],
                routes=dict(Counter(w["route"] for w in workload.values() if "route" in w)),
                eligibility_disagreements=excluded, errors=errors, error_counts=dict(counts),
                omitted=[k for k, d in decisions.items() if d == "not_examined"],
                silent_omissions=[m["unit_id"] for m in frozen["members"]
                                  if m["missing"] and m["unit_id"] in decisions],
                skipped_slots=[s["slot_id"] for s in frozen["inputs"] if s["eligibility"] == "eligible"
                               and s["status"] == "not_examined"],
                scores=scores, by_group=stratified, workload=workload, labor=labor,
                positive_count_difference=delta if complete else None,
                percentage_point_difference=100 * delta / n if complete else None,
                coverage_basis="Scores compare frozen drafts with current adjudications. Scored evidence "
                               "adequacy comes from the supplied audit. Reference counts separately use "
                               "Phase 2 assessments. Off-roster reviews require manual reconciliation.",
                status="Preparation only. Draft decisions, no automatic acceptance or independent validation.",
                uncertainty="Descriptive rehearsal only. No generalization, fitted thresholds or precision limits.")


@atomic
def save_audit(db, event_id, audit_id, *, predictions_revision, workload, author, reason, previous=None):
    """Persist an audit rehearsal with exact reference and workload pins."""
    payload = audit(db, event_id, predictions_revision, workload=workload)
    return append(db, event_id, "audit", audit_id, previous, predictions_revision, author, reason, payload)


def objectives():
    """D42 research objectives, kept entirely separate from draft scores."""
    return dict(source="Edition 5 D42", status="Unvalidated objectives. No thresholds fitted.",
                item_presence_precision_min=0.99, visible_major_garment_recall_min=0.98,
                subtype_precision_min=0.97, observable_attribute_precision_min=0.97,
                unsupported_composition_claims_max=0, automatic_resolution_min=0.90,
                owner_intervention_below=0.05, routine_owner_minutes_per_collection_below=15)
