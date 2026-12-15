"""D36 counts over a declared event, optionally under common view restrictions."""
from collections import Counter, defaultdict

from ._base import checked, one, rows, text

ANGLES = ("front", "three_quarter", "side", "back", "other", "unknown")


def records(db, event_id):
    """All subject-views with effective dispositions, including unresolved ones."""
    checked(db)
    return rows(db, """SELECT s.*,v.view_id,v.subject_id,v.angle,v.usable,v.limitation,
           d.decision,d.status,d.match_revision,d.appearance_id AS proposed_appearance,
           CASE WHEN d.status='matched' THEN d.appearance_id END AS appearance_id,
           CASE WHEN d.status='matched' THEN d.role END AS role,
           CASE WHEN d.status='matched' THEN d.state_id END AS state_id,
           c.photographer,c.agency,c.origin,c.sequence_id,c.house_relation,
           c.independence_group,c.independence_basis,
           p.credit AS source_credit,p.availability,p.provenance,
           CASE WHEN s.kind='clip' AND s.edit='continuous' AND s.playback=1
                     AND s.timebase_verified=1 AND d.role='walk' AND d.status='matched'
                     AND v.usable=1 THEN s.end_ms-s.start_ms END AS timed_ms
        FROM evidence_slots s JOIN evidence_views v USING(event_id,slot_id,capture_id)
        JOIN evidence_dispositions d USING(event_id,view_id,capture_id)
        JOIN evidence_captures c USING(event_id,capture_id)
        JOIN evidence_sources p USING(event_id,source_id)
        WHERE s.event_id=? ORDER BY s.source_id,s.ordinal,s.slot_id,v.view_id""", text(event_id))


def _orders(db, event_id, active):
    orders = rows(db, """SELECT * FROM evidence_orders o WHERE event_id=? AND revision=(
                      SELECT max(revision) FROM evidence_orders h WHERE h.event_id=o.event_id
                      AND h.order_id=o.order_id) ORDER BY order_id""", event_id)
    for order in orders:
        order["current"] = True
        for end in ("before", "after"):
            view = active.get(order[end+"_view"])
            if not view or view["match_revision"] != order[end+"_revision"]:
                order["current"] = False
            else:
                order[end] = view["appearance_id"]
    return orders


def _cycle(start, end, edges):
    """An edge is contested if any active reconciled path reverses it."""
    pending, seen = [end], set()
    while pending:
        node = pending.pop()
        if node == start:
            return True
        if node not in seen:
            pending.extend(edges[node])
            seen.add(node)
    return False


def _precedence(orders):
    """Current reconciled edges and explicitly disputed pairs, without assuming adjacency."""
    edges = defaultdict(set)
    disputed = set()
    for edge in orders:
        if not edge["current"] or edge["kind"] != "reconciled":
            continue
        a, b = edge["before"], edge["after"]
        if edge["status"] == "supported":
            edges[a].add(b)
        if edge["status"] == "disputed":
            disputed.add(frozenset((a, b)))
    return edges, disputed


def contested_order(db, event_id, before, after):
    """Check a supported reconciled pair against all current sources, including new ones."""
    active = {v["view_id"]: v for v in rows(db, """SELECT view_id,match_revision,appearance_id
        FROM evidence_current_matches WHERE event_id=?""", event_id)}
    edges, disputed = _precedence(_orders(db, event_id, active))
    return frozenset((before, after)) in disputed or _cycle(before, after, edges)


def _sequence(event, orders, linked):
    edges, disputed = _precedence(orders)
    supported = set()
    for a in list(edges):
        for b in edges[a]:
            if _cycle(a, b, edges):
                disputed.add(frozenset((a, b)))
            elif frozenset((a, b)) not in disputed:
                supported.add((a, b))
    return dict(orders=orders, reconciled_pairs=len(supported),
                ordered_appearances=sorted({item for pair in supported for item in pair}),
                disputed_pairs=len(disputed), gaps=event["sequence_gaps"], gap_basis=event["gap_basis"],
                repeated_views=sum(r["role"] != "walk" for r in linked))


def _views(linked):
    by_appearance = defaultdict(lambda: defaultdict(set))
    for r in linked:
        views = by_appearance[r["appearance_id"]]
        if not r["usable"]:
            continue
        if r["angle"] in ANGLES[:-1]:
            views[r["angle"]].add(r["capture_id"])
        if r["kind"] == "detail":
            views["detail"].add(r["capture_id"])
        if r["kind"] == "clip":
            views["motion"].add(r["capture_id"])
    counts = {look: {kind: len(items) for kind, items in kinds.items()}
              for look, kinds in by_appearance.items()}
    return dict(usable_groups_by_appearance=counts,
                appearances_by_type={kind: sum(kind in groups for groups in counts.values())
                                     for kind in (*ANGLES[:-1], "detail", "motion")},
                unknown_usability=sum(r["usable"] is None for r in linked),
                unknown_angle=sum(r["angle"] in (None, "unknown") for r in linked),
                timed_clips=len({r["slot_id"] for r in linked if r["timed_ms"] is not None}))


def _independence(linked):
    captures = {row["capture_id"]: row for row in linked}
    known = {key: sorted({r[key] for r in captures.values() if r[key]})
             for key in ("photographer", "agency", "origin", "sequence_id", "independence_group")}
    missing = {key: sum(not r[key] for r in captures.values()) for key in known}
    return dict(capture_groups=len(captures), known=known, unknown=missing,
                house_relation=dict(Counter(r["house_relation"] for r in captures.values())),
                documented_sequences=len(known["sequence_id"]) if known["sequence_id"] else None,
                independent_sequences=(len(known["independence_group"])
                                       if captures and not missing["independence_group"] else None))


def _opportunities(targets, assessments, active):
    evidence = defaultdict(list)
    for check in assessments:
        view = active.get(check["view_id"])
        if view and view["match_revision"] == check["match_revision"]:
            evidence[check["target_id"]].append(check)
    groups = defaultdict(list)
    for target in targets:
        question = (target["region"], target["side"], target["feature"], target["requirement"])
        groups[question].append(target)
    regions, features = [], []
    for (region, side, feature, requirement), population in groups.items():
        eligible = [r for r in population if r["eligibility"] == "eligible"]
        counts = Counter()
        limits = Counter()
        for target in eligible:
            checks = evidence[target["target_id"]]
            counts["examined"] += any(c["visibility"] != "unexamined" for c in checks)
            counts["clear"] += any(c["visibility"] == "clear" for c in checks)
            counts["adequate"] += any(c["adequate"] for c in checks)
            counts["measurable"] += any(c["measurable"] for c in checks)
            limits.update(c["visibility"] for c in checks if c["visibility"] != "clear")
            if not checks:
                limits["unexamined"] += 1
        (features if feature else regions).append(dict(
            region=region, side=side, feature=feature, requirement=requirement,
            eligible=len(eligible), examined=counts["examined"], clear=counts["clear"],
            adequate=counts["adequate"], measurable=counts["measurable"],
            unresolved=len(eligible)-counts["adequate"],
            excluded=sum(t["eligibility"] == "excluded" for t in population),
            eligibility_unknown=sum(t["eligibility"] == "unknown" for t in population),
            visibility_limits=dict(limits)))
    return regions or None, features or None


def _report(event, selected, targets, assessments, orders, total_conflict):
    linked = [row for row in selected if row["status"] == "matched"]
    ids = {r["appearance_id"] for r in linked}
    total = event["verified_total"]
    valid = total is not None and not total_conflict
    regions, features = _opportunities(targets, assessments, {r["view_id"]: r for r in linked})
    return dict(collection=dict(
        matched_appearances=len(ids), verified_total=total, total_basis=event["total_basis"],
        expected=event["expected"], missing=total-len(ids) if valid else None,
        fraction=len(ids)/total if valid else None, total_conflict=total_conflict,
        subject_views=len(selected), linked_views=len(linked), unresolved_views=len(selected)-len(linked),
        dispositions=dict(Counter(r["status"] for r in selected))),
        sequence=_sequence(event, orders, linked), views=_views(linked),
        anatomical=regions, detail=features, independence=_independence(linked))


def coverage(db, event_id, *, angles=None, min_width=None):
    """Return all six dimensions, combined and by source. None means unknown.

    The opportunity population remains fixed under restrictions. Ordered pairs
    are attributed to the source cited for precedence. They're never inferred
    from slot ordinals, filenames, adjacency, or presentation time alone.
    """
    checked(db)
    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", text(event_id))
    if angles is not None and (isinstance(angles, str) or not angles or set(angles)-set(ANGLES)):
        raise ValueError("Supply a list of comparable angles")
    if min_width is not None and (type(min_width) is not int or min_width < 1):
        raise ValueError("Supply a positive minimum width")
    all_views = records(db, event_id)
    observed = {r["appearance_id"] for r in all_views if r["status"] == "matched"}
    total_conflict = event["verified_total"] is not None and len(observed) > event["verified_total"]
    selected = [r for r in all_views
                if (angles is None or (r["angle"] or "unknown") in angles)
                and (min_width is None or (r["width"] or 0) >= min_width)]
    targets = rows(db, "SELECT * FROM evidence_targets WHERE event_id=? ORDER BY target_id", event_id)
    assessments = rows(db, """SELECT * FROM evidence_assessments a WHERE event_id=?
                       AND revision=(SELECT max(revision) FROM evidence_assessments h
                           WHERE h.event_id=a.event_id AND h.target_id=a.target_id AND h.view_id=a.view_id)""",
                       event_id)
    active = {r["view_id"]: r for r in selected if r["status"] == "matched"}
    orders = _orders(db, event_id, active)
    report = _report(event, selected, targets, assessments, orders, total_conflict)
    report.update(event_id=event_id, restrictions=dict(angles=angles, min_width=min_width), by_source={})
    for source in rows(db, "SELECT * FROM evidence_sources WHERE event_id=? ORDER BY source_id", event_id):
        key = source["source_id"]
        items = [r for r in selected if r["source_id"] == key]
        sub = _report(event, items, targets, assessments,
                      [o for o in orders if o["source_id"] == key], total_conflict)
        slots = {r["slot_id"]: r["position"] for r in items if not r["parent_id"]}
        missing = None
        if source["numbering"] == "one_based" and source["stated_count"] and all(slots.values()):
            missing = source["stated_count"] - len({int(pos) for pos in slots.values()})
        sub.update(original_slots=len(slots), stated_count=source["stated_count"],
                   unrepresented_numbers=missing, medium=source["medium"], availability=source["availability"])
        report["by_source"][key] = sub
    report["views"]["video_sources"] = dict(Counter(
        r["availability"] for r in report["by_source"].values() if r["medium"] == "video")) or None
    return report
