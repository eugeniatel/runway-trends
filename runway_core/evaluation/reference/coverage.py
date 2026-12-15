"""Check the boundaries of a declared D40 sweep. No evidence delivery."""

from ...observations.storage import text
from ...visual import ZONES
from .ledger import revision


def expect(row, required, optional=()):
    if not isinstance(row, dict) or not set(required) <= row.keys() <= set(required) | set(optional):
        raise ValueError(f"Expected fields {sorted(required)} with optional {sorted(optional)}")


def _exposure(data, assignment, features):
    """An omitted declaration is unknown, even when the split says unseen."""
    scalar = ["appearance", "drafts", "scores", "publisher_hints", "other_reviews"]
    if assignment.get("family_id"):
        scalar.append("family")
    expect(data, ["basis"], [*scalar, "captures", "features"])
    text(data["basis"])
    flags = {k: data.get(k, "unknown") for k in scalar}
    for group, keys in (("captures", assignment["captures"]), ("features", features)):
        values = data.get(group, {})
        if not isinstance(values, dict) or not values.keys() <= set(keys):
            raise ValueError("Unexpected exposure scope")
        for k in sorted(keys):
            flags[group + "/" + k] = values.get(k, "unknown")
    if any(v not in ("unseen", "unknown", "exposed") for v in flags.values()):
        raise ValueError("Invalid exposure declaration")
    return {k: v for k, v in flags.items() if v != "unseen"}


def coverage(db, event, inventory, tasks, plan, packets, records):
    if not isinstance(inventory, list):
        raise ValueError("Supply reviewer inventories as a list")
    first = next(iter(tasks.values()))["frozen"]
    features = {t["roster"]["feature_id"] for t in tasks.values()}
    features.update(r["feature_id"] for r in records.values())
    # An issued token alone does not establish that the view can be examined.
    blocked = {v for v, in db.execute("""
        WITH lineage(view_id,source_view) AS (
            SELECT view_id,view_id FROM evidence_views WHERE event_id=?
            UNION SELECT view_id,ancestor_id FROM evidence_ancestors WHERE event_id=?)
        SELECT l.view_id FROM lineage l JOIN evidence_views v ON v.view_id=l.source_view
        JOIN evidence_slots s USING(event_id,slot_id) JOIN evidence_sources p USING(event_id,source_id)
        WHERE v.event_id=? AND p.availability IN ('unavailable','inadequate')""", (event, event, event))}
    usable = {(v["appearance_id"], v["view_id"], v["match_revision"]) for v in plan["views"]
              if v["status"] == "matched" and v["usable"] == 1 and v["view_id"] not in blocked}
    seen, claimed, checks, gaps = set(), set(), [], []
    for row in inventory:
        expect(row, ["appearance_id", "reviewer", "exposure", "regions"], ["whole", "pending"])
        pair = look, reader = row["appearance_id"], row["reviewer"]
        text(*pair)
        if pair not in packets or not packets[pair] or pair in seen:
            raise ValueError("Need a distinct reviewer packet for this held-out look")
        seen.add(pair)
        label = dict(appearance_id=look, reviewer=reader)
        risks = _exposure(row["exposure"], plan["assignments"][look], features)
        if risks:
            gaps.append(dict(label, issue="prior_or_unknown_exposure", details=risks))
        pending = row.get("pending", [])
        if not isinstance(pending, list):
            raise ValueError("List pending discoveries")
        text(*pending)
        if pending:
            gaps.append(dict(label, issue="pending_discovery", details=pending))
        regions = row["regions"]
        if not isinstance(regions, dict) or not regions.keys() <= ZONES.keys():
            raise ValueError("Expected D40 region keys")
        for zone in ("whole", *ZONES):
            cell = (row if zone == "whole" else regions).get(zone)
            if cell is None:
                gaps.append(dict(label, zone=zone, issue="not_examined"))
                continue
            expect(cell, ["status", "reason", "tokens"], [] if zone == "whole" else ["readings"])
            status, tokens, readings = cell["status"], cell["tokens"], cell.get("readings", [])
            text(cell["reason"])
            if status not in ("complete", "partial", "not_examined", "not_observable",
                              "indeterminate", "conflicting"):
                raise ValueError("Unknown sweep status")
            if not isinstance(tokens, list) or not isinstance(readings, list):
                raise ValueError("List packet tokens and reading pins")
            text(*tokens)
            if len(set(tokens)) != len(tokens) or not set(tokens) <= packets[pair].keys():
                raise ValueError("Unknown, duplicate or foreign reviewer token")
            views = {packets[pair][t] for t in tokens}
            if status == "not_examined" and tokens:
                raise ValueError("An unexamined area cannot cite inspection evidence")
            if status != "complete":
                gaps.append(dict(label, zone=zone, issue=status))
            elif not any((look, *v) in usable for v in views):
                gaps.append(dict(label, zone=zone, issue="no_usable_view"))
            for pin in readings:
                key = revision(pin, event)
                r = records.get(key)
                if not r or (r["appearance_id"], r["author"], r["stage"]) != (*pair, "blind"):
                    raise ValueError("Need this reviewer's blind observation head")
                if not {(e["view_id"], e["match_revision"]) for e in r["evidence"]} <= views:
                    raise ValueError("Reading evidence outside the declared regional check")
                claimed.add(key)
            checks.append(dict(label, zone=zone, declared_status=status,
                               matches=[dict(view_id=v, match_revision=m) for v, m in sorted(views)],
                               readings=readings))
    for look, reader in sorted(packets.keys() - seen):
        gaps.append(dict(appearance_id=look, reviewer=reader, issue="missing_inventory"))
    for look in first["appearances"]:
        if not any(k == look for k, _ in packets):
            gaps.append(dict(appearance_id=look, reviewer=None, issue="missing_packet"))
    for key, r in records.items():
        if r["stage"] == "blind" and key not in claimed:
            gaps.append(dict(appearance_id=r["appearance_id"], reviewer=r["author"],
                             issue="undeclared_reading", reading=r["pin"]))
    return dict(checks=checks, gaps=gaps, complete=not gaps, required_regions=list(ZONES))
