"""D42 preparation. Split whole appearances before freezing draft decisions.

The exposure ledger is an operator declaration. This module does not select
samples, certify independence, deliver media, fit thresholds or accept drafts.
"""

from collections import defaultdict
from dataclasses import asdict
import json

from research import benchmark

from .. import evidence, observations as obs
from ..observations.storage import atomic, dump, rows, text
from .counts import inputs, _report
from .procedures import answers, draft_procedure, pin_rows, procedure
from .storage import append, require


def _views(db, event_id):
    return rows(db, """SELECT d.*,v.subject_id,v.usable,v.angle,s.slot_id,s.parent_id,s.source_id,
            s.sha256,s.kind,s.start_ms,s.end_ms,c.sequence_id,p.version,p.quality
        FROM evidence_dispositions d JOIN evidence_views v USING(event_id,view_id,capture_id)
        JOIN evidence_slots s USING(event_id,slot_id,capture_id)
        JOIN evidence_captures c USING(event_id,capture_id)
        JOIN evidence_sources p USING(event_id,source_id)
        WHERE d.event_id=? ORDER BY d.view_id""", (event_id,))


def _prior(db, event_id, assignments, unseen_designs):
    # Even withdrawn splits are evidence of prior use. Do not promote known
    # development cases, or recycle a previously opened holdout as fresh.
    used = set()
    for kind, raw in db.execute("""SELECT kind,payload FROM measurement_snapshots
            WHERE event_id=? AND kind IN ('split','predictions')""", (event_id,)):
        previous = json.loads(raw)
        if kind == "predictions":
            used.update(("appearance", look) for look in previous["appearances"])
            used.update(("capture", key) for key in previous["captures"])
            used.update(("family", key) for key in previous["families"])
        else:
            for look, item in previous["assignments"].items():
                if item["split"] == "development" or item["exposure"] != "unseen":
                    used.add(("appearance", look))
                    used.update(("capture", key) for key in item["captures"])
                    if item.get("family_id"):
                        used.add(("family", item["family_id"]))
    # A rematch or a later addition of a frame to an existing sequence
    # cannot reset the exposure history of the original capture.
    sequences = dict(db.execute("SELECT capture_id,sequence_id FROM evidence_captures WHERE event_id=?",
                                (event_id,)))
    used_sequences = {sequences[k] for kind, k in used if kind == "capture" and sequences.get(k)}
    for look, item in assignments.items():
        if item["split"] != "development":
            keys = {("appearance", look)}
            keys.update(("capture", key) for key in item["captures"])
            if unseen_designs:
                keys.add(("family", item["family_id"]))
            if used & keys or any(sequences.get(c) in used_sequences for c in item["captures"]):
                raise ValueError("Recorded prior exposure to an appearance, capture or family")


def _ledger(looks, views, assignments, unseen_designs, whole_sequences):
    if not isinstance(assignments, dict) or set(assignments) != looks:
        raise ValueError("Assign every registered appearance exactly once")
    if type(unseen_designs) is not bool:
        raise ValueError("Explicit boolean required for unseen_designs")
    if whole_sequences is not None and (not isinstance(whole_sequences, dict)
                                        or not all(isinstance(v, list) for v in whole_sequences.values())):
        raise ValueError("Supply complete sequence rosters as named lists")
    matched = defaultdict(list)
    for view in views:
        if view["status"] == "matched":
            matched[view["appearance_id"]].append(view)
    ledger, groups, cases = {}, {}, []
    for look, item in sorted(assignments.items()):
        if not isinstance(item, dict) or set(item) - {"split", "exposure", "basis", "family_id",
                                                      "family_exposure", "captures"}:
            raise ValueError("Unexpected exposure declaration")
        split, family = item.get("split"), item.get("family_id")
        prior = item.get("exposure", "unknown")
        text(look, item.get("basis"))
        if split not in ("development", "calibration", "blind"):
            raise ValueError("Unknown partition")
        if family is not None:
            text(family)
        if unseen_designs and family is None:
            raise ValueError("The unfamiliar-design check requires a family for every look")
        captures = {v["capture_id"] for v in matched[look]}
        declarations = item.get("captures", {key: "unknown" for key in captures})
        if not isinstance(declarations, dict) or set(declarations) != captures:
            raise ValueError("Declare prior use for the complete set of matched captures")
        exposure = [prior, *declarations.values()]
        if family is not None or "family_exposure" in item:
            exposure.append(item.get("family_exposure", "unknown"))
        if any(value not in ("unknown", "exposed", "unseen") for value in exposure):
            raise ValueError("Unknown exposure label")
        if split != "development":
            if set(exposure) != {"unseen"}:
                raise ValueError("Held-out looks, captures and relevant families must be unseen")
            if not any(v["usable"] != 0 for v in matched[look]):
                raise ValueError("No reviewable matched view on held-out appearance")
        ledger[look] = dict(item, exposure=prior, captures=declarations)
        for view in matched[look]:
            sequence = view["sequence_id"]
            if sequence and groups.setdefault(sequence, split) != split:
                raise ValueError("Capture sequence crosses partitions")
            cases.append(benchmark.Case(view["view_id"], look, view["capture_id"], split, prior, family))
    if whole_sequences is not None and set(matched) != {c.appearance_id for c in cases}:
        raise ValueError("A sequence has unmatched appearances")
    benchmark.preflight(cases, unseen_designs=unseen_designs, whole_sequences=whole_sequences)
    return ledger, [asdict(c) for c in cases]


@atomic
def freeze_split(db, event_id, split_id, *, roster_revision, assignments, selection, method,
                 author, reason, unseen_designs=False, whole_sequences=None, previous=None, scoring=None):
    """Freeze declared development, calibration and blind groups for one visual task.

    assignments maps each appearance to split, exposure, basis and captures
    (capture ID -> exposure). Use unseen, exposed or unknown. For unfamiliar
    designs also supply family_id and family_exposure. Declare representative
    or targeted selection separately. method names the exact draft procedure.
    Optional scoring declares answer semantics (see procedures.procedure).
    For example, scoring={"kind": "numeric", "unit": "px"}.
    """
    text(method)
    roster = require(db, event_id, roster_revision, "roster")
    if roster["basis"] != "visual" or selection not in ("representative", "targeted"):
        raise ValueError("Declare a visual task and one selection design")
    if any(slot["eligibility"] == "unknown" for slot in roster["slots"]):
        raise ValueError("Resolve disputed eligibility before freezing an audit")
    looks = {r["appearance_id"] for r in roster["population"]["appearances"]}
    views = _views(db, event_id)
    ledger, cases = _ledger(looks, views, assignments, unseen_designs, whole_sequences)
    _prior(db, event_id, ledger, unseen_designs)
    _references_open(db, event_id, {k: v for k, v in ledger.items() if v["split"] != "development"})
    payload = dict(method=method, selection=selection, assignments=ledger, cases=cases, views=views,
                   procedure=procedure(db, roster, scoring),
                   unseen_designs=unseen_designs, whole_sequences=whole_sequences,
                   feature_id=roster["feature_id"], rule_revision=roster["rule_revision"],
                   thresholds=None, independence="Declared only. No selection or verification performed.")
    return append(db, event_id, "split", split_id, previous, roster_revision, author, reason, payload)


def _permissions(db, event_id, views, looks):
    sources = {v["source_id"] for v in views if v["status"] == "matched"
               and v["appearance_id"] in looks and v["usable"] != 0}
    return {s: evidence.require_use(db, event_id, s, "evaluation")["revision"] for s in sorted(sources)}


def _references_open(db, event_id, sample):
    # Check the whole appearance, including other tasks and prior matches.
    known = db.execute("""SELECT r.appearance_id,e.capture_id,c.sequence_id FROM obs_readings r
        LEFT JOIN obs_evidence e USING(event_id,revision_id)
        LEFT JOIN evidence_captures c USING(event_id,capture_id)
        WHERE r.event_id=? AND r.stage<>'draft'
        UNION SELECT b.appearance_id,b.capture_id,c.sequence_id FROM obs_blind_views b
        JOIN evidence_captures c USING(event_id,capture_id) WHERE b.event_id=?""", (event_id, event_id))
    captures = {c for item in sample.values() for c in item["captures"]}
    sequences = {s for c, s in db.execute(
        "SELECT capture_id,sequence_id FROM evidence_captures WHERE event_id=?", (event_id,))
        if c in captures and s}
    if any(look in sample or c in captures or s in sequences for look, c, s in known):
        raise ValueError("Freeze predictions before opening any reference review on the held-out looks")


def _prepare(db, event_id, split_revision, plan, partition, ceiling):
    sample = {k: item for k, item in plan["assignments"].items() if item["split"] == partition}
    looks = sorted(sample)
    if not looks:
        raise ValueError("Empty partition")
    _prior(db, event_id, sample, plan["unseen_designs"])
    _references_open(db, event_id, sample)
    permissions = _permissions(db, event_id, plan["views"], looks)
    roster_id = db.execute("SELECT parent FROM measurement_snapshots WHERE revision=?",
                           (split_revision,)).fetchone()[0]
    roster = require(db, event_id, roster_id, "roster")
    data = [s for s in inputs(db, event_id, roster, "draft") if s["appearance_id"] in sample]
    if {s["appearance_id"] for s in data} != set(sample):
        raise ValueError("Every sampled look needs a declared opportunity")
    pin_rows(db, event_id, roster, data)
    version = draft_procedure(db, event_id, plan["method"], data)
    packet = {(v["appearance_id"], v["view_id"], v["match_revision"]) for v in plan["views"]
              if v["status"] == "matched" and v["usable"] != 0 and v["source_id"] in permissions}
    if any((s["appearance_id"], v["view_id"], v["match_revision"]) not in packet
           for s in data for v in s.get("input_views", [])):
        raise ValueError("Visual inputs outside the frozen evaluation packet")
    if any(e["source_id"] not in permissions for s in data for e in s["evidence"]):
        raise ValueError("Draft cites evidence outside the permitted packet")
    members = _report(roster, data, {})["members"]
    # Eligibility comes from the frozen roster, never a draft's answer.
    eligible = {s["slot_id"] for s in data if s["eligibility"] == "eligible"}
    bilateral = roster["policy"]["rollup"] == "both_sides"
    frame = [m for m in members if bilateral or eligible.intersection(m["slots"])]
    predictions = answers(plan["procedure"], frame, data)
    return dict(partition=partition, method=plan["method"], selection=plan["selection"],
                procedure=plan["procedure"], draft_procedure=version, answers=predictions,
                roster_revision=roster_id, appearances=looks, evaluation_permissions=permissions,
                captures=sorted({c for item in sample.values() for c in item["captures"]}),
                families=sorted({v["family_id"] for v in sample.values() if v.get("family_id")}),
                inputs=data, members=members, prior_revision=ceiling,
                decisions={k: p["decision"] for k, p in predictions.items()},
                status="Frozen drafts only. No automatic acceptance.")


@atomic
def freeze_joint_predictions(db, event_id, split_revisions, *, partition, author, reason):
    """Freeze several predeclared tasks on the same sample in one transaction.

    Returns one prediction revision per split in input order. Every task is
    checked against the full prior history before any row is written. A
    later call cannot add a task to this sample, even after supersession.
    """
    if partition not in ("calibration", "blind"):
        raise ValueError("Freeze calibration or blind separately")
    if not isinstance(split_revisions, (list, tuple)) or not split_revisions:
        raise ValueError("Supply a nonempty list of split revisions")
    plans = [require(db, event_id, i, "split") for i in split_revisions]
    tasks = set()
    for plan in plans:
        if any(plan[k] != plans[0][k] for k in ("selection", "assignments", "unseen_designs",
                                               "whole_sequences", "views")):
            raise ValueError("Joint freeze requires the same sample, exposure and selection design")
        p = plan["procedure"]["proposition"]
        task = (p["feature_id"], p["qualifier"], p["family_id"], p["unit"], p.get("value"))
        if task in tasks:
            raise ValueError("Duplicate review task")
        tasks.add(task)
    ceiling = db.execute("SELECT coalesce(max(revision_id),0) FROM obs_revisions").fetchone()[0]
    payloads = [_prepare(db, event_id, i, plan, partition, ceiling)
                for i, plan in zip(split_revisions, plans)]
    return [append(db, event_id, "predictions", dump([i, partition]), None, i, author, reason,
                   dict(payload, joint_split_revisions=list(split_revisions)))
            for i, payload in zip(split_revisions, payloads)]


def freeze_predictions(db, event_id, split_revision, *, partition, author, reason):
    """Lock one task. Use freeze_joint_predictions for a common multi-task sample."""
    return freeze_joint_predictions(db, event_id, [split_revision], partition=partition,
                                    author=author, reason=reason)[0]


@atomic
def review_packet(db, event_id, predictions_revision, appearance_id, *, reviewer):
    """Issue only Phase 3 blind tokens for a frozen, permitted whole appearance."""
    frozen = require(db, event_id, predictions_revision, "predictions")
    if appearance_id not in frozen["appearances"]:
        raise ValueError("Appearance outside this partition")
    return obs.blind_packet(db, event_id, appearance_id, reviewer=reviewer)


def review_changes(db, event_id, item, parent):
    data = item["payload"]
    if item["kind"] == "split":
        return ["evidence"] if data["views"] != _views(db, event_id) else []
    if item["kind"] == "predictions":
        try:
            permissions = _permissions(db, event_id, parent["payload"]["views"], data["appearances"])
        except PermissionError:
            return ["evaluation_permission"]
        # Revisions of the draft after the lock cannot rewrite the tested predictions.
        return ["evaluation_permission"] if permissions != data["evaluation_permissions"] else []
    from .audit import reference_inputs
    return ["references"] if reference_inputs(db, event_id, parent["payload"]) != data["inputs"] else []
