"""Versioned downstream records. Callers supply the calculation and its result."""

import json
import math

from ..dependencies import ledger, observation
from .definitions import EDITION
from .registry import rule
from .storage import append, atomic, dump, one, rows, text, token

REQUIRED = {
    "measurement": ("unit", "denominator", "calculation", "uncertainty"),
    "transformation": ("reference", "retained", "change", "effect", "alternative"),
    "finding": ("statement", "limitations", "uncertainty"),
}


@atomic
def derive(db, event_id, kind, result_id, *, scope, payload, inputs, author, method, reason,
           challenges=(), references=(), previous=None, methodology=EDITION,
           origin="unspecified", run_id=None):
    """Store an externally computed result with pinned support and counterexamples.

    Use either integer observation-ledger pins only or typed dictionaries
    from runway_core.dependencies for ALL inputs, challenges and references.
    previous is always the observation-ledger head of this same result.
    payload may include additional JSON data, e.g. raw landmarks. Recalculation
    appends a new result with the prior head in previous, even when it is stale.
    """
    text(event_id, kind, result_id, scope)
    if kind not in REQUIRED or not isinstance(payload, dict):
        raise ValueError("Expected a measurement, transformation or finding payload")
    text(*(payload.get(key) for key in REQUIRED[kind]))
    if kind == "measurement":
        value = payload.get("value")
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError("A measurement needs a finite numeric value")
    data = dump(payload)
    if json.loads(data) != payload:
        raise ValueError("Preserve payload fields using JSON-compatible types")
    groups = dict(support=inputs, challenge=challenges, reference=references)
    if not inputs or not all(isinstance(group, (list, tuple)) for group in groups.values()):
        raise ValueError("Specify supporting revision IDs and any other pins as lists")
    revision = append(db, event_id, kind, dump([result_id]), result_id, previous, author,
                      origin, method, methodology, reason, run_id)
    # Check after appending. A result cannot consume itself, its superseded
    # version or an intermediate result that depends on the superseded version.
    ledger.attach(db, event_id, revision, groups)
    db.execute("INSERT INTO obs_results VALUES (?,?,?,?)", (event_id, revision, scope, data))
    return revision


@atomic
def stale(db, event_id):
    """Latest work requiring reassessment, with the obsolete input and cause."""
    from ..visual.evidence import temporal_changes

    text(event_id)
    result = rows(db, """SELECT h.revision_id,h.kind,h.object_id,r.feature_id,r.stage,
        i.cause_id,i.cause FROM obs_revisions h JOIN obs_invalid i USING(revision_id)
        LEFT JOIN obs_readings r USING(event_id,revision_id)
        WHERE h.event_id=? AND NOT EXISTS (
            SELECT 1 FROM obs_revisions n WHERE n.previous=h.revision_id)
        ORDER BY h.revision_id,i.cause_id,i.cause""", (event_id,))
    causes = temporal_changes(db, event_id)
    for revision, issues in ledger.changes(db, event_id).items():
        causes.setdefault(revision, []).extend(issues)
    if causes:
        for head in rows(db, """SELECT h.revision_id,h.kind,h.object_id,r.feature_id,r.stage FROM obs_heads h
                LEFT JOIN obs_readings r USING(event_id,revision_id) WHERE h.event_id=?""", (event_id,)):
            for cause in causes.get(head["revision_id"], ()):
                result.append(dict(head, **cause))
        result.sort(key=lambda row: (row["revision_id"], row["cause_id"], row["cause"]))
    return result


@atomic
def history(db, event_id, *, kind=None, object_id=None):
    """Find revision IDs, including old and invalidated readings or derived results.

    For an observation, object_id is its entity ID. This is an operator view of
    all contributors and stages, unsuitable as a blind review packet.
    """
    from ..visual.evidence import temporal_changes

    text(event_id)
    if kind is not None and kind not in {"observation", "claim", *REQUIRED}:
        raise ValueError("Unknown revision kind")
    if object_id is not None:
        text(object_id)
    result = rows(db, """SELECT h.revision_id,h.kind,h.object_id,h.previous,h.author,h.origin,
        h.method,h.methodology,h.run_id,h.reason,h.created_at,n.revision_id AS superseded_by,
        NOT EXISTS(SELECT 1 FROM obs_invalid i WHERE i.revision_id=h.revision_id) AS current,
        r.feature_id,r.rule_revision,r.stage,r.basis,r.status,r.region,r.side,r.state_id
        FROM obs_revisions h LEFT JOIN obs_readings r USING(event_id,revision_id)
        LEFT JOIN obs_revisions n ON n.previous=h.revision_id
        WHERE h.event_id=? AND (? IS NULL OR h.kind=?) AND (? IS NULL OR h.object_id=?)
        ORDER BY h.revision_id""", (event_id, kind, kind, object_id, object_id))
    invalid = temporal_changes(db, event_id)
    if any(r["kind"] in REQUIRED for r in result):
        invalid.update(ledger.changes(db, event_id))
    for item in result:
        item["pin"] = observation(event_id, item["revision_id"], kind=item["kind"])
        if item["revision_id"] in invalid:
            item["current"] = 0
    return result


def current(db, event_id, *, kind=None, object_id=None):
    """Only supported derived heads. observations.current still lists readings."""
    if kind is not None and kind not in REQUIRED:
        raise ValueError("Expected a derived result kind")
    return [r for r in history(db, event_id, kind=kind, object_id=object_id)
            if r["kind"] in REQUIRED and r["current"]]


@atomic
def detail(db, event_id, revision_id):
    """Read immutable history, including invalidated support.

    dependencies lists typed pins with roles and positions. pins always
    includes every input. inputs retains the legacy integers for an
    observation-only input list, and uses typed pins across ledgers.
    """
    from ..visual.evidence import temporal_changes

    text(event_id)
    token(revision_id)
    key = event_id, revision_id
    item = one(db, """SELECT h.*,n.revision_id AS superseded_by FROM obs_revisions h
               LEFT JOIN obs_revisions n ON n.previous=h.revision_id
               WHERE h.event_id=? AND h.revision_id=?""",
               key, "No such revision in this event")
    del item["stream"]
    item["invalid"] = rows(db, """SELECT cause_id,cause FROM obs_invalid WHERE revision_id=?
                                 ORDER BY cause_id,cause""", (revision_id,))
    item["invalid"].extend(temporal_changes(db, event_id, revision_id).get(revision_id, ()))
    derived = item["kind"] in REQUIRED
    if derived:
        item["invalid"].extend(ledger.changes(db, event_id, revision_id).get(revision_id, ()))
    item["current"] = not item["invalid"]
    item["pin"] = observation(event_id, revision_id, kind=item["kind"])
    item["dependencies"] = ledger.links(db, event_id, revision_id, derived=derived)
    # Never return a partial list that could drop the population when copied.
    item["pins"] = [d["pin"] for d in item["dependencies"]]
    if all("input_id" in d for d in item["dependencies"]):
        item["inputs"] = [d["input_id"] for d in item["dependencies"]]
    else:
        item["inputs"] = item["pins"]
    if item["kind"] == "observation":
        item.update(one(db, """SELECT r.*,e.kind AS entity_kind,e.label,e.subject_id,e.parent_id,
            s.description AS state FROM obs_readings r JOIN obs_entities e USING(event_id,entity_id)
            LEFT JOIN evidence_states s USING(event_id,appearance_id,state_id)
            WHERE r.event_id=? AND r.revision_id=?""", key, "Missing observation"))
        item["alternatives"] = json.loads(item["alternatives"])
        item["participants"] = rows(db, """SELECT p.position,e.* FROM obs_participants p
            JOIN obs_entities e USING(event_id,entity_id)
            WHERE p.event_id=? AND p.relationship_id=? ORDER BY p.position""",
                                    (event_id, item["entity_id"]))
        if item["family_id"]:
            item["family"] = one(db, "SELECT * FROM obs_families WHERE event_id=? AND family_id=?",
                                 (event_id, item["family_id"]), "Missing family")
        item["rule"] = rule(db, item["feature_id"], item["rule_revision"])
        item["evidence"] = rows(db, """SELECT e.*,v.subject_id AS capture_subject,s.source_id,
            s.slot_id,s.locator,s.position,s.start_ms,s.end_ms,r.state_id,r.role AS match_role
            FROM obs_evidence e JOIN evidence_views v USING(event_id,view_id)
            JOIN evidence_slots s USING(event_id,slot_id)
            JOIN evidence_reviews r USING(event_id,view_id,match_revision)
            WHERE e.event_id=? AND e.revision_id=? ORDER BY e.view_id,e.side,e.clue""", key)
    elif item["kind"] == "claim":
        item.update(one(db, "SELECT * FROM obs_claims WHERE event_id=? AND revision_id=?",
                        key, "Missing claim"))
    else:
        item.update(one(db, "SELECT * FROM obs_results WHERE event_id=? AND revision_id=?",
                        key, "Missing result"))
        item["payload"] = json.loads(item["payload"])
    return item


@atomic
def trace(db, event_id, revision_id):
    """Return pinned ancestry once per input. Only observation rows have revision_id.

    Each row has a typed pin. Snapshots retain their original payloads,
    including unresolved cells, even when their parents have been superseded.
    A historical draft can be stale independently of a frozen prediction.
    """
    text(event_id)
    token(revision_id)
    records, snapshots, evidence = {}, {}, {}
    pending = [revision_id]
    while pending:
        key = pending.pop()
        if key in records:
            continue
        item = records[key] = detail(db, event_id, key)
        pending.extend(d["input_id"] for d in item["dependencies"] if "input_id" in d)
        if item["kind"] not in REQUIRED:
            continue
        for edge in rows(db, """SELECT * FROM result_dependencies WHERE event_id=? AND revision_id=?
                       ORDER BY role,position""", (event_id, key)):
            if edge["namespace"] == "evidence":
                source = ledger.resolve(db, edge)
                evidence[dump([source["pin"], source["payload"]])] = source
                continue
            from .. import measurement

            revision = edge["revision"]
            while revision is not None and revision not in snapshots:
                snapshot = snapshots[revision] = measurement.detail(db, event_id, revision)
                pending.extend(pin["revision"] for pin in snapshot["observation_pins"])
                revision = snapshot["parent"]

    ordered = [records[key] for key in sorted(records)]
    if not snapshots and not evidence:
        return ordered
    return ([row for row in ordered if row["kind"] not in REQUIRED]
            + list(evidence.values()) + [snapshots[key] for key in sorted(snapshots)]
            + [row for row in ordered if row["kind"] in REQUIRED])
