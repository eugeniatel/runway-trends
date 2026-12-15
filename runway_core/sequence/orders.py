"""Event-wide order context, source-specific precedence graphs and scenarios."""

from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json


def digest(value):
    raw = json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                     separators=(",", ":"))
    if json.loads(raw) != value:
        raise ValueError("Use finite JSON with string object keys")
    return sha256(raw.encode()).hexdigest()


def label(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip() or "\0" in value:
        raise ValueError("Expected a nonempty name or description")
    return value


def _closure(looks, pairs):
    graph = {a: set() for a in looks}
    for a, b in pairs:
        graph[a].add(b)
    for via in looks:
        for destinations in graph.values():
            if via in destinations:
                destinations.update(graph[via])
    return graph


def _track(looks, kind, source_id, edges):
    """Discard disputed pairs and all cycle edges. Never break ties by ID."""
    disputed = {frozenset([e["before"], e["after"]]) for e in edges if e["status"] == "disputed"}
    candidates = [e for e in edges if e["status"] == "supported"]
    reaches = _closure(looks, [(e["before"], e["after"]) for e in candidates])
    pairs, pins = set(), []
    for edge in candidates:
        a, b = edge["before"], edge["after"]
        if a in reaches[b] or frozenset([a, b]) in disputed:
            disputed.add(frozenset([a, b]))
            continue
        pairs.add((a, b))
        pins.append(edge["pin"])
    # Bounds refer only to ranks among the registered walks, never runway positions.
    after = _closure(looks, pairs)
    ranks = {a: [1 + sum(a in dest for dest in after.values()), len(looks) - len(after[a])]
             for a in looks}
    unique = None
    if looks and not disputed and all(low == high for low, high in ranks.values()):
        unique = sorted(looks, key=lambda a: ranks[a][0])
    return dict(kind=kind, source_id=source_id, pins=pins, precedence=sorted(map(list, pairs)),
                disputed=sorted(sorted(pair) for pair in disputed), registered_rank_ranges=ranks,
                unique_order=unique)


def _snapshot(db, event_id):
    from .. import dependencies, evidence
    from ..observations.storage import one, rows

    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", (event_id,), "Unknown event")
    looks = [row[0] for row in db.execute(
        "SELECT appearance_id FROM evidence_appearances WHERE event_id=? ORDER BY appearance_id",
        (event_id,))]
    # Reuse Phase 2's head and endpoint validity checks, including stale heads.
    sequence = evidence.coverage(db, event_id)["sequence"]
    edges = sequence["orders"]
    sources = rows(db, """SELECT source_id,locator,medium,publisher,version,published_on,
        recorded_on,credit,provenance,scope,limitations,quality,availability,stated_count,
        numbering,completeness FROM evidence_sources WHERE event_id=? ORDER BY source_id""",
                   (event_id,))
    views = rows(db, """SELECT d.view_id,d.status,d.match_revision,d.appearance_id,d.role,d.state_id,
        s.slot_id,s.source_id,s.capture_id,s.position,s.ordinal,s.locator,s.start_ms,s.end_ms,
        s.edit,s.phase,s.sha256,s.parent_id,v.subject_id,v.usable
        FROM evidence_dispositions d JOIN evidence_views v USING(event_id,view_id,capture_id)
        JOIN evidence_slots s USING(event_id,capture_id,slot_id)
        WHERE d.event_id=? ORDER BY d.view_id""", (event_id,))
    for view in views:
        if view["status"] == "matched":
            view["pin"] = dependencies.match(event_id, view["view_id"], view["match_revision"])
    grouped = defaultdict(list)
    grouped["reconciled", None] = []
    for edge in edges:
        edge["pin"] = dependencies.order(event_id, edge["order_id"], edge["revision"])
        key = (edge["kind"], None if edge["kind"] == "reconciled" else edge["source_id"])
        if edge["current"] and edge["status"] != "rejected":
            grouped[key].append(edge)
        else:
            grouped.setdefault(key, [])
    tracks = [_track(looks, *key, group) for key, group in sorted(grouped.items())]
    context = dict(event_id=event_id, appearances=looks, event=event, sources=sources,
                   views=views, edges=edges, tracks=tracks,
                   pins=[pin for track in tracks for pin in track["pins"]])
    return dict(context, digest=digest(context))


def _verified(db, event, q):
    from .. import measurement
    from ..dependencies import measurement as pin

    revision = q["pin"]["revision"]
    if type(revision) is not int or q["pin"] != pin(event, revision):
        raise ValueError("Expected an event measurement pin")
    live = measurement.detail(db, event, revision)
    if (not live["current"] or live["kind"] != "measurement" or q["current"] is not True
            or digest(q["payload"]) != digest(live["payload"])
            or q["scenario"] not in live["payload"]["reports"]):
        raise ValueError("Stale, altered or unselected measurement")
    return digest(dict(pin=q["pin"], payload=q["payload"], scenario=q["scenario"]))


def with_orders(db, dataset):
    """Return a detached copy with a current, reproducible order snapshot."""
    from ..evidence._base import atomic

    enriched = deepcopy(dataset)
    event = label(dataset["event_id"])
    with atomic(db):
        context = _snapshot(db, event)
        if dataset["appearances"] != context["appearances"]:
            raise ValueError("Expected every registered appearance in the collection inventory")
        enriched["orders"] = context
        enriched["orders"]["questions"] = {
            key: _verified(db, event, q) for key, q in dataset["questions"].items()}
    return enriched


def context_of(dataset):
    orders = dataset.get("orders")
    if not orders:
        raise ValueError("Use sequence.with_orders(db, dataset) first")
    context = {k: v for k, v in orders.items() if k != "questions"}
    if (context["event_id"] != dataset["event_id"] or context["appearances"] != dataset["appearances"]
            or digest({k: v for k, v in context.items() if k != "digest"}) != context["digest"]):
        raise ValueError("Changed order context")
    return context


def recheck_orders(db, snapshot):
    """Compare order context in the caller's SQLite view. Use a fresh transaction for review."""
    from ..evidence._base import atomic

    context = snapshot.get("orders", snapshot.get("order_context", snapshot))
    with atomic(db):
        expected = {k: v for k, v in context.items() if k != "questions"}
        return digest(_snapshot(db, context["event_id"])) == digest(expected)


def _hypothesis(spec, context):
    label(spec.get("basis"))
    positions = spec.get("positions")
    if not isinstance(positions, list) or not positions:
        raise ValueError("Provide all positions for a hypothetical ordering")
    rank = {}
    for i, entry in enumerate(positions):
        if entry is None or entry == {"gap": "unknown"}:
            continue
        group = [entry] if isinstance(entry, str) else entry
        if not isinstance(group, list) or (isinstance(entry, list) and len(group) < 2):
            raise ValueError("Positions are IDs, tied groups, null or unknown gaps")
        for look in group:
            if label(look) in rank:
                raise ValueError("Repeated appearance in scenario")
            rank[look] = i
    if set(rank) != set(context["appearances"]):
        raise ValueError("Name every registered appearance exactly once")
    total = context["event"]["verified_total"]
    gaps = context["event"]["sequence_gaps"]
    missing = positions.count(None)
    variable = {"gap": "unknown"} in positions
    if ((total is not None and (variable or len(rank) + missing != total))
            or (gaps is not None and (missing < gaps and not variable
                                      or gaps == 0 and (variable or missing)))):
        raise ValueError("Account for documented gaps and the verified total")
    pairs = next(t["precedence"] for t in context["tracks"] if t["kind"] == "reconciled")
    conflicts = [[a, b] for a, b in pairs if rank[a] >= rank[b]]
    return dict(positions=positions, basis=spec["basis"], conflicts=conflicts,
                scope="Counterfactual order" if conflicts else "Explicit hypothetical ordering",
                withheld_reason=None, pins=[])


def scenario(spec, context):
    if not isinstance(spec, dict):
        raise ValueError("Expected a named scenario")
    name = label(spec.get("name"))
    kind = spec.get("kind")
    allowed = {"kind", "name"}
    if kind == "hypothetical":
        allowed.update(("basis", "positions", "assignments"))
    elif kind in ("planned", "published", "observed", "edited"):
        allowed.add("source_id")
        label(spec.get("source_id"))
    elif kind != "reconciled":
        raise ValueError("Unknown order kind")
    if set(spec) - allowed:
        raise ValueError("Unsupported scenario fields or attempt to supply an evidenced order")
    if kind == "hypothetical":
        return dict(name=name, kind=kind, **_hypothesis(spec, context))
    source = spec.get("source_id")
    track = next((t for t in context["tracks"] if (t["kind"], t["source_id"]) == (kind, source)), None)
    if track is None:
        raise ValueError("No such order track")
    order = track["unique_order"]
    event = context["event"]
    n = len(context["appearances"])
    reasons = []
    if track["disputed"]:
        reasons.append("Contested precedence")
    if not order:
        reasons.append("No unique ordering of all registered appearances")
    if kind == "reconciled":
        scope = "Reconciled passage of registered appearances"
        if event["verified_total"] not in (None, n):
            reasons.append("Registration differs from verified total")
        if event["sequence_gaps"] != 0 and not (
                event["sequence_gaps"] is None and event["verified_total"] == n):
            reasons.append("Missing or undocumented sequence coverage")
    else:
        scope = "Source order restricted to registered appearances. Lags count registered ranks only."
    return dict(name=name, kind=kind, scope=scope, source_id=source, pins=track["pins"],
                registered_rank_ranges=track["registered_rank_ranges"],
                positions=None if reasons else order, withheld_reason=", ".join(reasons) or None)


def spans(positions):
    """One null consumes a position. Never interpolate across ties or unknown distances."""
    start, group = 1, []
    for i, entry in enumerate(positions, 1):
        if isinstance(entry, (list, dict)):
            if group:
                yield start, group
            start, group = i + 1, []
        else:
            group.append(entry)
    if group:
        yield start, group
