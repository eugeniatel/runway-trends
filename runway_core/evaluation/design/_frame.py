"""Read D42 sampling inputs without retrieving any media or reviewer answers."""

from collections import defaultdict
import json

from ... import dependencies, measurement, observations
from ...measurement import review
from ...observations.storage import one, rows, text
from ...synthesis.replay import digest


def _snapshot(db, event_id, pin, kind):
    revision = dependencies._revision(pin, event_id, "measurement", kind)
    item = measurement.detail(db, event_id, revision)
    if item["pin"] != pin:
        raise ValueError(f"Expected a {kind} revision")
    return item


def _history(db, event_id):
    """Withdrawn plans and locks can still document exposure under D42."""
    history = []
    for revision, kind in db.execute("""SELECT revision,kind FROM measurement_snapshots
            WHERE event_id=? AND kind IN ('split','predictions') ORDER BY revision""", (event_id,)):
        pin = dependencies.measurement(event_id, revision, kind=kind)
        item = _snapshot(db, event_id, pin, kind)
        data = item["payload"]
        if kind == "split":
            ledger = data["assignments"]
            used = sorted(k for k, v in ledger.items()
                          if v["split"] == "development" or v["exposure"] != "unseen")
            families = {k: v["family_id"] for k, v in ledger.items() if v.get("family_id")}
        else:
            used = data["appearances"]
            families = {}  # Original assignments are retained on the parent split.
        history.append(dict(pin=pin, current=item["current"], invalid=item["invalid"],
                            used=used, families=families))
    return history


def _shared_assets(db, event_id):
    # Phase 2 indexes a particular instant or interval. Group distinct times
    # on the same asset too, without returning its path or URL.
    assets = defaultdict(set)
    for identity, capture in db.execute(
            "SELECT identity,capture_id FROM evidence_assets WHERE event_id=?", (event_id,)):
        kind, value = json.loads(identity)[:2]
        assets[digest([kind, value])].add(capture)
    return {key: sorted(captures) for key, captures in sorted(assets.items()) if len(captures) > 1}


def read_frame(db, event_id, protocol, exposure):
    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", (event_id,), "Unknown event")
    appearances = rows(db, """SELECT appearance_id,walk_id FROM evidence_appearances
        WHERE event_id=? ORDER BY appearance_id""", (event_id,))
    scope = set(protocol.get("features", []))
    if "roster" in protocol:
        item = _snapshot(db, event_id, protocol["roster"], "roster")
        data = item["payload"]
        if not item["current"] or data["basis"] != "visual":
            raise ValueError("Expected a current visual roster")
        if any(s["eligibility"] == "unknown" for s in data["slots"]):
            raise ValueError("Resolve disputed eligibility before allocating this roster")
        scope.add(data["feature_id"])

    captures = rows(db, """SELECT capture_id,sequence_id,independence_group FROM evidence_captures
        WHERE event_id=? ORDER BY capture_id""", (event_id,))
    matches = rows(db, """SELECT r.appearance_id,r.view_id,r.match_revision,v.capture_id
        FROM evidence_reviews r JOIN evidence_views v USING(event_id,view_id)
        WHERE r.event_id=? AND r.status='matched' ORDER BY r.view_id,r.match_revision""", (event_id,))
    readings = rows(db, """SELECT revision_id,appearance_id,feature_id,family_id,stage,origin
        FROM obs_readings JOIN obs_revisions USING(event_id,revision_id)
        WHERE event_id=? ORDER BY revision_id""", (event_id,))
    for row in readings:
        # A currently proposed machine output may be waiting for the joint
        # freeze. A superseded or withdrawn draft is always earlier use.
        row["pending_draft"] = (row["stage"] == "draft" and row["origin"] in ("machine", "software")
                                and (not scope or row["feature_id"] in scope)
                                and observations.detail(db, event_id, row["revision_id"])["current"])
    opened = rows(db, """SELECT DISTINCT appearance_id,view_id,match_revision,capture_id
        FROM obs_blind_views WHERE event_id=? ORDER BY view_id,match_revision""", (event_id,))
    parents = dict(db.execute("""SELECT family_id,parent_id FROM obs_families
        WHERE event_id=? AND parent_id IS NOT NULL ORDER BY family_id""", (event_id,)))
    return dict(event=event, appearances=appearances, views=review._views(db, event_id),
                captures=captures, shared_assets=_shared_assets(db, event_id),
                match_history=matches, readings=readings, opened=opened,
                family_parents=parents, history=_history(db, event_id), exposure=exposure,
                roster=protocol.get("roster"), unseen_designs=protocol.get("unseen_designs", False),
                whole_sequences=protocol.get("whole_sequences"), features=protocol.get("features", []))


def _labels(mapping):
    if not isinstance(mapping, dict):
        raise ValueError("Expected exposure by identifier")
    for key, status in mapping.items():
        text(key)
        if status not in ("unknown", "exposed", "unseen"):
            raise ValueError("Unknown exposure label")
    return mapping


def declarations(frame):
    """Use Phase 5 to check the complete ledger before considering any holdouts."""
    looks = {a["appearance_id"] for a in frame["appearances"]}
    exposure = frame["exposure"]
    if not isinstance(exposure, dict) or set(exposure) != looks:
        raise ValueError("Declare exposure for every registered appearance exactly once")
    assignments = {}
    for look, entry in exposure.items():
        if not isinstance(entry, dict) or "split" in entry:
            raise ValueError("Supply exposure before assigning any split")
        item = dict(entry, split="development")
        _labels(item.pop("features", {}))
        families = _labels(item.pop("families", {}))
        if families:
            family = item.setdefault("family_id", min(families))
            text(family)
            if family in families and item.setdefault("family_exposure", families[family]) != families[family]:
                raise ValueError("Conflicting family exposure")
        if item.get("family_id") is not None:
            item.setdefault("family_exposure", "unknown")
        elif "family_exposure" in item:
            raise ValueError("Family exposure requires a family ID")
        assignments[look] = item
    return review._ledger(looks, frame["views"], assignments, frame["unseen_designs"],
                          frame["whole_sequences"])[0]


def groups(frame, ledger):
    """Group conservatively for allocation only. Never create new matches or design IDs."""
    edges = defaultdict(set)
    reasons = defaultdict(set)

    def join(a, b):
        edges[a].add(b)
        edges[b].add(a)

    def flag(look, kind, status):
        if status != "unseen":
            reasons["appearances", look].add(f"{look} {kind} {status}")

    reviewable = set()
    for view in frame["views"]:
        if view["status"] == "matched" and view["usable"] != 0:
            reviewable.add(view["appearance_id"])
        elif view["status"] in ("candidate", "disputed"):
            # A possible link constrains the split but supplies no reviewable view.
            join(("appearances", view["appearance_id"]), ("captures", view["capture_id"]))
    for match in frame["match_history"]:
        # A corrected match must not detach the former holder's exposure.
        join(("appearances", match["appearance_id"]), ("captures", match["capture_id"]))
    declared = {key for item in ledger.values() for key in item["captures"]}
    for capture in frame["captures"]:
        key = capture["capture_id"]
        node = ("captures", key)
        if key not in declared:
            reasons[node].add(f"capture {key} exposure unknown")
        if capture["sequence_id"]:
            join(node, ("capture_sequences", capture["sequence_id"]))
        if capture["independence_group"]:
            join(node, ("independence_groups", capture["independence_group"]))
    for asset, captures in frame["shared_assets"].items():
        for key in captures:
            join(("captures", key), ("shared_assets", asset))
    for sequence, members in (frame["whole_sequences"] or {}).items():
        for look in members:
            join(("appearances", look), ("whole_sequences", sequence))
    for child, parent in frame["family_parents"].items():
        join(("families", child), ("families", parent))
    for look, item in ledger.items():
        if look not in reviewable:
            reasons["appearances", look].add(f"{look} no reviewable matched view")
        flag(look, "appearance", item["exposure"])
        for key, status in item["captures"].items():
            flag(look, f"capture {key}", status)
        entry = frame["exposure"][look]
        features = entry.get("features", {})
        for feature in set(frame["features"]).union(features):
            flag(look, f"feature {feature}", features.get(feature, "unknown"))
        families = dict(entry.get("families", {}))
        if item.get("family_id"):
            families[item["family_id"]] = item["family_exposure"]
        for key, status in families.items():
            join(("appearances", look), ("families", key))
            flag(look, f"family {key}", status)
    for prior in frame["history"]:
        pin = prior["pin"]
        for look in prior["used"]:
            reasons["appearances", look].add(f"{look} prior {pin['kind']} revision {pin['revision']}")
        for look, family in prior["families"].items():
            join(("appearances", look), ("families", family))
    for reading in frame["readings"]:
        if reading["pending_draft"]:
            continue
        look = reading["appearance_id"]
        reasons["appearances", look].add(
            f"{look} prior {reading['stage']} reading {reading['revision_id']} ({reading['feature_id']})")
        if reading["family_id"]:
            join(("appearances", look), ("families", reading["family_id"]))
    for opened in frame["opened"]:
        look = opened["appearance_id"]
        reasons["appearances", look].add(f"{look} prior review packet {opened['view_id']}")

    seen = set()
    for look in sorted(ledger):
        start = ("appearances", look)
        if start in seen:
            continue
        pending = [start]
        linked = defaultdict(list)
        blocked = set()
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            linked[node[0]].append(node[1])
            blocked.update(reasons[node])
            pending.extend(edges[node] - seen)
        yield dict(group_id=look, reasons=sorted(blocked), **{
            key: sorted(linked[key]) for key in ("appearances", "captures", "capture_sequences",
                                                  "shared_assets", "independence_groups", "families",
                                                  "whole_sequences")})
