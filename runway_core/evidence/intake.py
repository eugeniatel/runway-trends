"""One event per packet. All inputs are references or supplied metadata only.

The packet has event, sources, captures, slots (with nested views), appearances,
states and targets. Only event.event_id is mandatory for a partial update.
Sources may additionally declare an 'event' identity subset to cross-check.
Every capture groups a shot or continuous sequence. Keep the same subject_id
within it across frames and copies. Give unrelated subjects different IDs.
Use a fresh source_id for a different edition. No rights or match decisions
are imported from a source. Local paths require pre-existing storage permission.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit

from ._base import atomic, checked, day, one, rows, text
from .rights import permissions, require_use


class Quarantined(ValueError):
    """No part of this packet entered the registry. Keep the input separate."""


def _record(record, event_id):
    if not isinstance(record, dict) or record.get("event_id", event_id) != event_id:
        raise ValueError("Invalid row or mixed event IDs")
    return dict(record, event_id=event_id)


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list of records")
    return value


def _reference(value, field):
    raw = text(value, field).strip()
    parts = urlsplit(raw)
    if field == "asset_url" and (parts.scheme not in ("http", "https") or not parts.netloc):
        raise ValueError("Use local_path for local assets")
    if parts.scheme in ("data", "file", "blob") or raw.startswith(("/", "~", "./", "../", "\\")):
        raise ValueError("Use a reference or accession ID, and local_path for permitted local assets")


def _put(db, table, data):
    # Only use column names from the known schema. Preserve idempotent imports
    # and reject all requests to rewrite the evidence behind a reviewed link.
    schema = db.execute(f"PRAGMA table_info(evidence_{table})").fetchall()
    types = {r[1]: r[2] for r in schema}
    if data.keys() - types.keys():
        raise ValueError(f"Unexpected {table} fields: {sorted(data.keys()-types.keys())}")
    for field, value in data.items():
        if value is None:
            continue
        if field in ("usable", "timebase_verified"):
            if type(value) is not bool:
                raise ValueError(f"Expected a boolean for {field}")
        elif field in ("locator", "asset_url"):
            _reference(value, field)
        elif field == "anchors":
            data[field] = json.dumps(sorted({text(cue).strip().casefold() for cue in _list(value)}))
        elif field in ("recorded_on", "published_on", "shown"):
            day(value)
        elif types[field] == "INTEGER":
            if type(value) is not int:
                raise ValueError(f"Expected integer for {field}")
        elif types[field] == "REAL":
            if type(value) not in (float, int) or not math.isfinite(value):
                raise ValueError(f"Expected finite number for {field}")
        else:
            text(value, field)
    keys = [r[1] for r in schema if r[5]]
    where = " AND ".join(f"{key}=?" for key in keys)
    existing = rows(db, f"SELECT * FROM evidence_{table} WHERE {where}",
                    *(text(data.get(key), key) for key in keys))
    if existing:
        changed = {k: v for k, v in data.items() if existing[0][k] != v}
        if not changed:
            return
        # A partial event can acquire a census or additional provenance.
        # Never replace facts, identities, defaults or match inputs on re-import.
        if table not in ("events", "captures", "sources") or any(
                existing[0][key] is not None for key in changed):
            raise ValueError(f"Conflicting {table} metadata for existing ID")
        fields = ",".join(f"{field}=?" for field in changed)
        db.execute(f"UPDATE evidence_{table} SET {fields} WHERE {where}",
                   (*changed.values(), *(data[k] for k in keys)))
        return
    names = ",".join(data)
    marks = ",".join("?" for _ in data)
    db.execute(f"INSERT INTO evidence_{table} ({names}) VALUES ({marks})", tuple(data.values()))


def _event(db, event):
    if not isinstance(event, dict):
        raise ValueError("Expected event object")
    key = text(event.get("event_id"), "event_id")
    _put(db, "events", dict(event))
    saved = one(db, "SELECT * FROM evidence_events WHERE event_id=?", key)
    season = saved["season"] or ""
    year = saved["year"]
    if year is not None:
        suffix = re.fullmatch(r"[^0-9]+(\d{2}|\d{4})", season)
        if not 1000 <= year <= 9999 or (suffix and not str(year).endswith(suffix[1])):
            raise ValueError("Season and collection year disagree")
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shows'").fetchone():
        for legacy in rows(db, "SELECT house,line,shown,season FROM shows WHERE id=?", key):
            if any(saved[k] is not None and saved[k] != v for k, v in legacy.items()):
                raise ValueError("Event conflicts with the existing inventory show")
    return saved


def _asset_keys(slot):
    """Exact URL, path or previously supplied digest, never a publisher position."""
    keys = []
    for key in ("sha256", "asset_url", "local_path"):
        if slot.get(key) is not None:
            value = text(slot[key])
            if key == "sha256":
                if not re.fullmatch("[0-9a-fA-F]{64}", value):
                    raise ValueError("Invalid SHA-256")
                value = slot[key] = value.lower()
            keys.append((key, value))
    if not keys:
        keys.append(("locator", text(slot.get("locator"))))
    return [json.dumps([kind, value, slot.get("start_ms"), slot.get("end_ms")])
            for kind, value in keys]


def _local_rights(db, event_id, source_id, slot, parent):
    if slot.get("local_path") is not None:
        if not Path(text(slot["local_path"])).is_absolute():
            raise ValueError("Supply an absolute local path")
        require_use(db, event_id, source_id, "storage")
        while parent:
            require_use(db, event_id, parent["source_id"], "derivatives")
            parent = _parent(db, event_id, parent)


def _parent(db, event_id, slot):
    if slot.get("parent_id") is not None:
        return one(db, "SELECT * FROM evidence_slots WHERE event_id=? AND slot_id=?",
                   event_id, text(slot["parent_id"]))


def _vogue(db, event, source, slot):
    """Check the full filename family even when an import arrives in parts."""
    asset = slot.get("asset_url")
    if not asset or slot.get("kind") != "photo":
        return []
    locator = source["locator"].partition("#")[0]
    if urlsplit(text(asset)).hostname != "assets.vogue.com":
        if urlsplit(locator).hostname in ("www.vogue.com", "vogue.com"):
            raise ValueError("Vogue collection asset is from a different host")
        return []
    number = text(slot.get("position"), "Vogue position")
    if not number.isascii() or not number.isdecimal() or slot["locator"] != f"{locator}#{number}":
        raise ValueError("Vogue slot disagrees with gallery")
    from collect_vogue import validate_reference

    signature, asset_id = validate_reference(event, locator, asset, int(number))
    for old in rows(db, """SELECT position,asset_url FROM evidence_slots WHERE event_id=?
                           AND source_id=? AND kind='photo' AND asset_url IS NOT NULL""",
                    event["event_id"], source["source_id"]):
        other, other_id = validate_reference(event, locator, old["asset_url"], int(old["position"]))
        if signature != other or (asset_id == other_id and number != old["position"]):
            raise ValueError("Mixed Vogue filename family or repeated photo ID")
    return [json.dumps(["vogue", asset_id])]


def _capture_provenance(db, key):
    if db.execute("""SELECT 1 FROM evidence_captures WHERE event_id=? AND sequence_id IS NOT NULL
            GROUP BY sequence_id HAVING count(DISTINCT independence_group)>1""", (key,)).fetchone():
        raise ValueError("One capture sequence cannot supply independent confirmations")


def _slot(db, event, item):
    key = event["event_id"]
    slot = _record(item, key)
    views = _list(slot.pop("views", []))
    text(slot.get("kind"), "slot kind")
    text(slot.get("locator"), "slot locator")
    text(slot.get("slot_id"), "slot ID")
    if not views:
        raise ValueError("Supply one view ID per subject, including unexamined subjects")
    source_id = text(slot.get("source_id"), "source_id")
    source = one(db, "SELECT * FROM evidence_sources WHERE event_id=? AND source_id=?", key, source_id)
    parent = _parent(db, key, slot)
    if (slot["kind"] in ("crop", "resize", "syndication")) != (parent is not None):
        raise ValueError("Only derivatives require a parent slot")
    _local_rights(db, key, source_id, slot, parent)
    if type(slot.get("position")) is int:
        slot["position"] = str(slot["position"])
    if source["numbering"] == "one_based" and slot.get("position") is not None:
        pos = text(slot["position"])
        if not pos.isascii() or not pos.isdecimal() or int(pos) <= 0:
            raise ValueError("Invalid one-based position")
        if source["stated_count"] and int(pos) > source["stated_count"]:
            raise ValueError("Position outside the declared range")
        if not parent and db.execute("""SELECT 1 FROM evidence_slots WHERE event_id=? AND source_id=?
                AND parent_id IS NULL AND slot_id<>? AND ltrim(position,'0')=?""",
                (key, source_id, slot["slot_id"], pos.lstrip("0"))).fetchone():
            raise ValueError("Duplicate numeric position")
    timed = slot.get("kind") in ("clip", "frame")
    if parent is None and (timed != (source["medium"] == "video") or source["medium"] == "document"):
        raise ValueError("Original slot kind disagrees with source medium")
    identities = _asset_keys(slot) + _vogue(db, event, source, slot)
    known = {row[0] for identity in identities for row in db.execute(
        "SELECT capture_id FROM evidence_assets WHERE event_id=? AND identity=?", (key, identity))}
    if timed and not slot.get("capture_id"):
        raise ValueError("Supply a capture group for frames and clips")
    if slot.get("sha256") and db.execute("""SELECT 1 FROM evidence_slots WHERE event_id=?
            AND (asset_url=? OR local_path=?) AND sha256<>?""",
            (key, slot.get("asset_url"), slot.get("local_path"), slot["sha256"])).fetchone():
        raise ValueError("Conflicting digests for one asset")
    if parent:
        known.add(parent["capture_id"])
    if slot.get("capture_id") is not None:
        known.add(text(slot["capture_id"]))
    if len(known) > 1:
        raise ValueError("Conflicting capture groups for one asset or derivative")
    capture = slot["capture_id"] = next(iter(known), "asset-" + sha256(identities[0].encode()).hexdigest())
    _put(db, "captures", dict(event_id=key, capture_id=capture))
    for identity in identities:
        _put(db, "assets", dict(event_id=key, identity=identity, capture_id=capture))
    _put(db, "slots", slot)
    for entry in views:
        view = _record(entry, key)
        subject = text(view.get("subject_id"), "subject_id")
        if parent:
            original = one(db, """SELECT angle FROM evidence_views
                       WHERE event_id=? AND slot_id=? AND subject_id=?""",
                key, parent["slot_id"], subject)
            if view.setdefault("angle", original["angle"]) != original["angle"]:
                raise ValueError("Derivative angle disagrees with parent")
        for field in ("slot_id", "capture_id"):
            if view.setdefault(field, slot[field]) != slot[field]:
                raise ValueError("Mismatched slot or capture")
        _put(db, "subjects", dict(event_id=key, capture_id=capture, subject_id=subject))
        _put(db, "views", view)


def intake(db, packet):
    """Register an atomic metadata batch. Replays cannot overwrite stored rows."""
    try:
        with atomic(db):
            tables = ("sources", "captures", "appearances", "states", "targets")
            if not isinstance(packet, dict) or set(packet) - {"event", "slots", *tables}:
                raise ValueError("Unexpected packet structure")
            event = _event(db, packet.get("event"))
            event_id = event["event_id"]
            for table in tables:
                for item in _list(packet.get(table, [])):
                    row = _record(item, event_id)
                    if table == "sources":
                        identity = row.pop("event", {})
                        if not isinstance(identity, dict) or any(
                                k not in event or event[k] != v for k, v in identity.items()):
                            raise ValueError("Source identifies a different event")
                    _put(db, table, row)
                    if table == "sources" and row.get("stated_count") and db.execute("""
                            SELECT 1 FROM evidence_slots JOIN evidence_sources USING(event_id,source_id)
                            WHERE event_id=? AND source_id=? AND numbering='one_based'
                            AND CAST(position AS INTEGER)>stated_count""",
                            (event_id, row["source_id"])).fetchone():
                        raise ValueError("Existing positions exceed the supplied source count")
            _capture_provenance(db, event_id)
            for item in _list(packet.get("slots", [])):
                _slot(db, event, item)
            return event_id
    except (ValueError, OverflowError, sqlite3.IntegrityError, KeyError, TypeError) as exc:
        raise Quarantined(f"Batch quarantined, no records imported. {exc}") from exc


def registry(db, event_id):
    """Return the event and its sources, with separate current rights and limits."""
    checked(db)
    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", text(event_id))
    sources = rows(db, "SELECT * FROM evidence_sources WHERE event_id=? ORDER BY source_id", event_id)
    for source in sources:
        source["permissions"] = permissions(db, event_id, source["source_id"])
    return dict(event=event, sources=sources)


def preview(db, packet):
    """Rehearse intake against the registry and return proposals, then roll back.

    Check suspected duplicates before intake. For a confirmed derivative supply
    its parent_id and kind. Group related frames with an explicit capture_id.
    """
    from .review import proposals

    with atomic(db):
        db.execute("SAVEPOINT evidence_preview")
        try:
            event_id = intake(db, packet)
            return proposals(db, event_id)
        finally:
            db.execute("ROLLBACK TO evidence_preview")
            db.execute("RELEASE evidence_preview")


def legacy_packet(show, source_id="vogue-collection"):
    """Translate only publisher references. Never import draft labels or assign matches."""
    from collect_vogue import validate_manifest

    try:
        gallery = validate_manifest(show)
        event = {name: show.get(name) for name in ("house", "line", "season", "shown")}
        event["event_id"] = text(show.get("id"))
        source = dict(source_id=source_id, locator=gallery, medium="photo", publisher="Vogue",
                      numbering="one_based", stated_count=show.get("expected"), credit=show.get("credit"))
        slots = []
        for row in show["looks"]:
            n = row["number"]
            ref = f"{source_id}/{n}"
            slots.append(dict(slot_id=ref, source_id=source_id, position=str(n), ordinal=n,
                              locator=row["url"], asset_url=row["image"], kind="photo",
                              views=[dict(view_id=ref + "/primary", subject_id="primary")]))
        return dict(event=event, sources=[source], slots=slots)
    except ValueError as exc:
        raise Quarantined(f"Legacy references quarantined. {exc}") from exc


def synthetic_case(event_id="example", *, extended=False):
    """A minimal, deliberately unmatched fixture. No network or media inputs."""
    cues = ["notched collar", "braid at right cuff"]
    packet = dict(
        event=dict(event_id=event_id, house="Synthetic House", scope="test only"),
        sources=[dict(source_id="gallery", locator="https://example.invalid/gallery", medium="photo")],
        appearances=[dict(appearance_id="a", walk_id="walk-a", basis="Collar and braid", anchors=cues),
                     dict(appearance_id="b", walk_id="walk-b", basis="Collar and belt",
                          anchors=["notched collar", "double belt"])],
        slots=[dict(slot_id="still", source_id="gallery", kind="photo", position="folio-B",
                    locator="https://example.invalid/gallery#folio-B",
                    views=[dict(view_id="front", subject_id="foreground", angle="front",
                                usable=True, anchors=list(cues))])])
    if extended:
        packet["event"].update(season="SS27", year=2027, format="runway",
                               line="mainline", limitations="Synthetic partial sequence")
        packet["sources"].extend([
            dict(source_id="details", medium="photo", category="detail",
                 locator="https://example.invalid/details", credit="Fixture studio",
                 historical_coverage="single event", stated_count=3, numbering="one_based",
                 cost="unknown", access="reference only", resolution="1200 x 900"),
            dict(source_id="film", medium="video", locator="https://example.invalid/film",
                 availability="available", limitations="Edited film")])
        packet["captures"] = [
            dict(capture_id="close", photographer="Synthetic artist", origin="Agency source",
                 house_relation="independent", sequence_id="still-series", basis="Fixture credit")]
        packet["states"] = [dict(appearance_id="a", state_id="turn", description="Cuff folded back")]
        packet["slots"].extend([
            dict(slot_id="detail", source_id="details", capture_id="close", kind="detail",
                 position="002", locator="https://example.invalid/details#2", width=1200, height=900,
                 views=[dict(view_id="cuff", subject_id="foreground", usable=True, anchors=cues[1:])]),
            dict(slot_id="pass", source_id="film", capture_id="walk", kind="clip", phase="turn",
                 locator="https://example.invalid/film#t=4", start_ms=4000, end_ms=5600,
                 edit="continuous", playback=1, timebase_verified=True,
                 views=[dict(view_id="near", subject_id="foreground", angle="side", usable=True),
                        dict(view_id="far", subject_id="background", usable=False, limitation="Blur")])])
        packet["targets"] = [
            dict(target_id="wrist", appearance_id="a", region="wrist", side="right", unit="appearance",
                 eligibility="eligible", basis="Regional sweep", requirement="Wrist visible"),
            dict(target_id="trim", appearance_id="a", region="wrist", side="right", unit="cuff",
                 feature="cuff trim", eligibility="eligible", basis="Sleeve present",
                 requirement="Trace entire cuff edge")]
    return packet
