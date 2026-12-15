"""Cross-ledger links, resolved under the caller's read or write savepoint."""

from collections import defaultdict
import json

from ..evidence.coverage import contested_order
from ..observations.storage import dump, one, require_current, rows, text, token
from . import observation

_EVIDENCE = {"order": {"order_id"}, "match": {"view_id"}, "assessment": {"target_id", "view_id"}}


def _validate(event_id, pin):
    if not isinstance(pin, dict):
        raise ValueError("Do not mix typed pins and integer observation revisions")
    namespace, kind = pin.get("namespace"), pin.get("kind")
    text(namespace, kind)
    expected = {"event_id", "namespace", "kind", "revision"}
    if namespace == "evidence" and kind in _EVIDENCE:
        expected.update(_EVIDENCE[kind])
        text(*(pin.get(k) for k in _EVIDENCE[kind]))
    elif namespace not in ("measurement", "observation"):
        raise ValueError("Unknown dependency namespace or evidence kind")
    if set(pin) != expected or pin["event_id"] != event_id:
        raise ValueError("Incomplete or foreign dependency pin")
    token(pin["revision"])


def _source(db, event_id, source_id):
    return one(db, """SELECT source_id,locator,medium,version,provenance,availability,quality,
                      limitations,scope FROM evidence_sources WHERE event_id=? AND source_id=?""",
               (event_id, source_id), "Unknown source")


def _evidence(db, pin, role):
    """Resolve a citation and recheck the precedence it supplies to a result."""
    event, kind, revision = pin["event_id"], pin["kind"], pin["revision"]
    reasons, data, matches = [], {}, []
    if kind == "order":
        row = one(db, """SELECT * FROM evidence_orders WHERE event_id=? AND order_id=?
                      ORDER BY revision DESC LIMIT 1""", (event, pin["order_id"]), "Unknown order")
        data.update(order=row, source=_source(db, event, row["source_id"]))
        matches = [(row[end + "_view"], row[end + "_revision"]) for end in ("before", "after")]
        if row["revision"] != revision:
            reasons.append("superseded")
    elif kind == "assessment":
        row = one(db, """SELECT * FROM evidence_assessments WHERE event_id=? AND target_id=?
                      AND view_id=? ORDER BY revision DESC LIMIT 1""",
                  (event, pin["target_id"], pin["view_id"]), "Unknown assessment")
        data["assessment"] = row
        matches = [(row["view_id"], row["match_revision"])]
        if row["revision"] != revision:
            reasons.append("superseded")
    else:
        matches = [(pin["view_id"], revision)]

    data["matches"] = []
    for view, version in matches:
        match = rows(db, """SELECT r.*,v.subject_id,s.slot_id,s.capture_id,s.source_id,
                   s.locator,s.position,s.sha256,s.start_ms,s.end_ms
            FROM evidence_current_matches m
            JOIN evidence_reviews r USING(event_id,view_id,match_revision)
            JOIN evidence_views v USING(event_id,view_id,capture_id)
            JOIN evidence_slots s USING(event_id,slot_id,capture_id)
            WHERE m.event_id=? AND m.view_id=? AND m.match_revision=?""", (event, view, version))
        if not match:
            reasons.append("match." + view)
        else:
            link = match[0]
            link["source"] = _source(db, event, link["source_id"])
            data["matches"].append(link)
    # A separately registered order can challenge the same pair without
    # revising either endpoint. Preserve disputed evidence as a challenge.
    if (kind == "order" and role == "support" and not reasons
            and data["order"]["kind"] == "reconciled"
            and contested_order(db, event, *(v["appearance_id"] for v in data["matches"]))):
        reasons.append("contested")
    return data, reasons


def _snapshot(db, pin):
    from .. import measurement

    item = measurement.detail(db, pin["event_id"], pin["revision"])
    if item["kind"] != pin["kind"]:
        raise ValueError("Mismatched measurement kind")
    return item


def attach(db, event_id, revision_id, groups):
    """Insert the ordered inputs before the result row seals both tables."""
    typed = any(isinstance(p, dict) for group in groups.values() for p in group)
    for role, group in groups.items():
        for position, pin in enumerate(group):
            if typed:
                _validate(event_id, pin)
            if not typed or pin["namespace"] == "observation":
                source_id = pin["revision"] if typed else pin
                parent = require_current(db, event_id, source_id)
                if typed and pin["kind"] != parent["kind"]:
                    raise ValueError("Mismatched observation kind")
                if source_id >= revision_id or (role == "support" and parent["kind"] == "claim"):
                    raise ValueError("Support requires a prior assessment or derived result")
                if parent["kind"] not in ("observation", "claim") and changes(db, event_id, source_id):
                    raise ValueError("Stale derived result")
                db.execute("INSERT INTO obs_dependencies VALUES (?,?,?,?,?)",
                           (event_id, revision_id, source_id, role, position))
                continue

            name = context = match_revision = None
            if pin["namespace"] == "measurement":
                item = _snapshot(db, pin)
                name, invalid = item["name"], item["invalid"]
            else:
                data, invalid = _evidence(db, pin, role)
                if pin["kind"] == "order" and role == "support" and data["order"]["status"] != "supported":
                    raise ValueError("Disputed or rejected order can only qualify or challenge a result")
                if pin["kind"] == "match":
                    match_revision = pin["revision"]
                elif pin["kind"] == "assessment":
                    match_revision = data["assessment"]["match_revision"]
                context = dump(data)
            if invalid:
                raise ValueError(f"Invalid or stale dependency: {invalid}")
            db.execute("""INSERT INTO result_dependencies
                (event_id,revision_id,role,position,namespace,kind,revision,snapshot_name,
                 order_id,view_id,match_revision,target_id,context) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                       (event_id, revision_id, role, position, pin["namespace"], pin["kind"],
                        pin["revision"], name, pin.get("order_id"), pin.get("view_id"),
                        match_revision, pin.get("target_id"), context))


def _pin(edge):
    return {key: edge[key] for key in ("namespace", "event_id", "kind", "revision",
                                        "order_id", "view_id", "target_id") if edge[key] is not None}


def resolve(db, edge):
    pin = _pin(edge)
    if pin["namespace"] == "measurement":
        return _snapshot(db, pin)
    saved = json.loads(edge["context"])
    current, reasons = _evidence(db, pin, edge["role"])
    if not reasons and current != saved:
        reasons.append("source")
    return dict(**pin, pin=pin, payload=saved, current=not reasons, invalid=reasons)


def changes(db, event_id, revision_id=None):
    """Propagate live causes to descendants through *every* observation role.

    obs_invalid handles the observation-only subgraph. A measurement can
    become stale even when no reading changed, so never use obs_current
    alone as a validity predicate for a derived result.
    """
    edges = rows(db, """WITH RECURSIVE lineage(result,ancestor) AS (
        SELECT revision_id,revision_id FROM obs_results
            WHERE event_id=? AND (? IS NULL OR revision_id=?)
        UNION
        SELECT l.result,d.input_id FROM lineage l JOIN obs_dependencies d
            ON l.ancestor=d.revision_id WHERE d.event_id=?
    ) SELECT l.result,e.* FROM lineage l JOIN result_dependencies e ON e.revision_id=l.ancestor
      ORDER BY l.result,e.revision_id,e.role,e.position""", (event_id, revision_id, revision_id, event_id))
    cache, causes = {}, defaultdict(list)
    for edge in edges:
        # Reuse checks only within this read transaction. Distinct evidence
        # links can record different metadata for the same review token.
        key = (edge["revision"] if edge["namespace"] == "measurement" else
               (edge["revision_id"], edge["role"], edge["position"]))
        if key not in cache:
            cache[key] = resolve(db, edge)["invalid"]
        for reason in cache[key]:
            causes[edge["result"]].append(dict(cause_id=edge["revision_id"], pin=_pin(edge),
                                               cause=edge["kind"] + "." + reason))
    return causes


def links(db, event_id, revision_id, *, derived):
    """Keep input_id exclusive to observation revisions, including review links."""
    key = event_id, revision_id
    edges = rows(db, """SELECT d.input_id,d.role,d.position,h.kind FROM obs_dependencies d
        JOIN obs_revisions h ON h.revision_id=d.input_id WHERE d.event_id=? AND d.revision_id=?""", key)
    for edge in edges:
        edge["pin"] = observation(event_id, edge["input_id"], kind=edge.pop("kind"))
    if derived:
        for edge in rows(db, "SELECT * FROM result_dependencies WHERE event_id=? AND revision_id=?", key):
            edges.append(dict(role=edge["role"], position=edge["position"], pin=_pin(edge)))
    order = {"review": 0, "support": 0, "challenge": 1, "attribution": 2, "reference": 2}
    return sorted(edges, key=lambda edge: (order[edge["role"]], edge["position"]))
