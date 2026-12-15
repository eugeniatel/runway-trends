"""Operator-only D178 rehearsal. Freeze before obtaining a reference.

    protocol = {"reference_scope": "All registered appearances and transitions",
                "matching_rule": "Same feature, case set and direction", "cutoffs": [1, 3]}
    key = freeze_findings(db, draft, protocol, author="operator", reason="Synthetic check")
    frozen = recheck_findings(db, key)

Cutoffs are positions in the saved synthesis queue. Both complete queues,
search history, proposals, wording and evidence stay in the draft. Optional
protocol.comparison pins a JSON configuration verbatim for a later scorer.
This step cannot authenticate the operator, validate that configuration,
establish independence or score findings. Keep the run out of reviewer packets.
"""

from . import _begin
from .. import evidence, observations, runs, synthesis
from ..observations.storage import dump, one, text
from ..synthesis.replay import digest, distinct_ids, snapshot
from ..visual.adapters import fields

__all__ = ["freeze_findings", "recheck_findings"]

_SCOPE = "D178 findings rehearsal v1"
_STEP = "freeze_findings"


def _sources(db, event, context):
    # Measurement and roster provenance includes linked readings and claims.
    ids = {key for group in ("questions", "rosters") for row in context[group].values()
           for key in row["source_versions"]}
    orders = context.get("orders", {})
    views = {v["view_id"] for v in orders.get("views", [])}
    for question in context["questions"].values():
        for cell in question["payload"]["inputs"]:
            views.update(link["view_id"] for key in ("assessments", "evidence") for link in cell[key])
    for group in ("views", "edges"):
        ids.update(row["source_id"] for row in orders.get(group, []))
    for change in context.get("transitions", []):
        for row in observations.trace(db, event, change["pin"]["revision"]):
            if row.get("source_id"):
                ids.add(row["source_id"])
            ids.update(link["source_id"] for link in row.get("evidence", []))
            views.update(link["view_id"] for link in row.get("evidence", []))
    # Keep permissions for a crop's original even when only the crop was matched.
    ancestors = {source for view, source in db.execute("""
        SELECT a.view_id,s.source_id FROM evidence_ancestors a
        JOIN evidence_views v ON v.event_id=a.event_id AND v.view_id=a.ancestor_id
        JOIN evidence_slots s ON s.event_id=v.event_id AND s.slot_id=v.slot_id
        WHERE a.event_id=?""", (event,)) if view in views}
    ids.update(ancestors)
    if not ids:
        raise ValueError("Need evidence with explicit evaluation permission")
    versions = {}
    for key in sorted(ids):
        permission = evidence.require_use(db, event, key, "evaluation")
        derivative = evidence.require_use(db, event, key, "derivatives") if key in ancestors else None
        source = one(db, "SELECT * FROM evidence_sources WHERE event_id=? AND source_id=?",
                     (event, key), "Missing source")
        versions[key] = dump(dict(version=source["version"], source_hash=digest(source),
                                  evaluation_revision=permission["revision"],
                                  permission_hash=digest(permission),
                                  derivative_hash=digest(derivative) if derivative else None))
    return versions


def _manifest(db, draft, settings):
    fields(settings, {"author", "reason", "protocol"})
    plan = settings["protocol"]
    fields(plan, {"reference_scope", "matching_rule", "cutoffs"}, {"comparison"})
    text(settings["author"], settings["reason"], plan["reference_scope"], plan["matching_rule"])
    if "comparison" in plan and (not isinstance(plan["comparison"], dict) or not plan["comparison"]):
        raise ValueError("Supply a nonempty comparison configuration")
    if not isinstance(draft, dict) or not isinstance(draft.get("context"), dict):
        raise ValueError("Need a verified synthesis draft")
    event, context = draft.get("event_id"), draft["context"]
    text(event)
    if context.get("event_id") != event:
        raise ValueError("Mismatched synthesis event")
    comparison = plan.get("comparison", {})
    if comparison.get("event_id", event) != event or ("roster" in comparison and
            distinct_ids(comparison["roster"]) != distinct_ids(context.get("appearances"))):
        raise ValueError("Comparison must concern the same event and appearance roster")
    cutoffs = plan["cutoffs"]
    if (not isinstance(cutoffs, list) or not cutoffs or
            any(type(k) is not int or k <= 0 for k in cutoffs) or cutoffs != sorted(set(cutoffs))):
        raise ValueError("Use distinct increasing positive integer cutoffs")
    try:
        sources = _sources(db, event, context)
        fresh = synthesis.verify(db, context, draft.get("request"))
    except (TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ValueError("Malformed synthesis draft") from exc
    if dump(fresh) != dump(draft):
        raise ValueError("Stale or altered synthesis draft")
    if cutoffs[-1] > len(fresh["results"]):
        raise ValueError("Cutoff exceeds the number of ranked proposals")
    for row in fresh["results"]:
        if (row["replay"]["status"] != "matched" or row["replay"]["issues"]
                or (row["status"] != "bounded_draft" and "duplicate_of" not in row)):
            raise ValueError("Unsupported proposal in the synthesis draft")
    return dict(collection=event, scope=_SCOPE, input_version=fresh["revision"],
                software_version=runs.software_version(), method_version=fresh["methodology"],
                sources=sources, models={}, settings=settings, steps=[_STEP])


def _version(db):
    # SQLite changes this token on commits from other connections only.
    return db.execute("PRAGMA data_version").fetchone()[0]


def freeze_findings(db, draft, protocol, *, author, reason):
    """Check a computed synthesis and lock the complete operator record once."""
    _begin(db)
    draft = snapshot(draft)
    settings = snapshot(dict(protocol=protocol, author=author, reason=reason))
    version = _version(db)
    manifest = _manifest(db, draft, settings)
    run_id = runs.start(db, manifest)

    def lock(work):
        # Public synthesis.verify requires a fresh transaction. Bridge the
        # gap to the write lock without accepting a concurrent correction.
        if (_version(work) != version or
                _sources(work, draft["event_id"], draft["context"]) != manifest["sources"]):
            raise ValueError("Work database changed during freeze")
        return draft

    saved = runs.perform(db, run_id, _STEP, lock)
    if _version(db) != version or dump(saved) != dump(draft):
        raise ValueError("Work database changed or conflicting saved findings")
    return run_id


def recheck_findings(db, run_id):
    """Return a detached rehearsal only after checking current support and rights."""
    _begin(db)
    version = _version(db)
    state = runs.status(db, run_id)
    manifest = state["manifest"]
    if (manifest["scope"] != _SCOPE or state["status"] != "completed"
            or set(state["completed"]) != {_STEP}):
        raise ValueError("Need a completed D178 findings rehearsal")
    saved = state["completed"][_STEP]
    current = _manifest(db, saved, manifest["settings"])
    if dump(current) != dump(manifest) or _version(db) != version:
        raise ValueError("Stale or incompatible findings rehearsal")
    return dict(event_id=current["collection"], draft=saved, protocol=current["settings"]["protocol"],
                run_id=run_id, status="rehearsal")
