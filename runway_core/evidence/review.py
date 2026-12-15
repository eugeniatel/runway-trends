"""Evidence decisions. Every positive link requires an explicit human review."""
from itertools import combinations
import json
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit

from ._base import atomic, checked, one, revision, rows, text


def _optional(value):
    return None if value is None else text(value)


def history(db, event_id, view_id):
    checked(db)
    one(db, "SELECT 1 FROM evidence_views WHERE event_id=? AND view_id=?", text(event_id), text(view_id))
    return rows(db, """SELECT * FROM evidence_reviews WHERE event_id=? AND view_id=?
                       ORDER BY match_revision""", event_id, view_id)


def review(db, event_id, view_id, status, appearance_id, *, reviewer, basis,
           expected_revision, role=None, state_id=None, alternative=None):
    """Append a candidate, matched, rejected or disputed link. Return its revision.

    The reviewer attests to the basis (distinctive contextual evidence, not a
    publisher slot or a label). A match need not be currently usable if another
    track member contradicts it. Check evidence_current_matches for support.
    """
    with atomic(db):
        new = revision(len(history(db, event_id, view_id)), expected_revision)
        if status == "matched":
            if role is None:
                role = "walk"
            item = one(db, """SELECT s.edit,src.availability FROM evidence_views v
                              JOIN evidence_slots s USING(event_id,slot_id)
                              JOIN evidence_sources src USING(event_id,source_id)
                              WHERE v.event_id=? AND v.view_id=?""", event_id, view_id)
            if item["availability"] == "unavailable":
                raise ValueError("Cannot match unavailable evidence")
            repeated = db.execute("""SELECT 1 FROM evidence_ancestors a
                JOIN evidence_dispositions d ON a.event_id=d.event_id AND a.ancestor_id=d.view_id
                WHERE a.event_id=? AND a.view_id=?
                  AND (a.edit='replay' OR d.role IN ('finale','replay'))""", (event_id, view_id))
            if role == "walk" and (item["edit"] == "replay" or repeated.fetchone()):
                raise ValueError("A replay cannot establish a primary walk")
        elif role is not None or state_id is not None:
            raise ValueError("Only supported decisions can assign a role or state")
        db.execute("""INSERT INTO evidence_reviews
                      (event_id,view_id,match_revision,status,appearance_id,role,state_id,
                       reviewer,basis,alternative) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                   (event_id, view_id, new, text(status), text(appearance_id), role,
                    _optional(state_id), text(reviewer), text(basis), _optional(alternative)))
        return new


def proposals(db, event_id):
    """Reproducible suggestions from registered context only. Never auto-accept.

    Report shared anchors, even when several appearances fit. Filename overlap
    is a duplicate lead only. Hashes and exact asset IDs already share captures.
    """
    checked(db)
    event_id = text(event_id)
    appearances = rows(db, """SELECT appearance_id,anchors FROM evidence_appearances
                              WHERE event_id=? ORDER BY appearance_id""", event_id)
    views = rows(db, """SELECT view_id,anchors FROM evidence_views
                        WHERE event_id=? ORDER BY view_id""", event_id)
    slots = rows(db, """SELECT slot_id,capture_id,asset_url,local_path,locator,parent_id,sha256
                        FROM evidence_slots WHERE event_id=? ORDER BY slot_id""", event_id)
    matches, duplicates = [], []
    for view in views:
        cues = set(json.loads(view["anchors"]))
        for look in appearances:
            shared = sorted(cues.intersection(json.loads(look["anchors"])))
            if shared:
                matches.append(dict(view_id=view["view_id"], appearance_id=look["appearance_id"],
                                    shared_anchors=shared))
    for slot in slots:
        path = urlsplit(slot["asset_url"] or slot["local_path"] or slot["locator"]).path
        slot["name"] = PurePosixPath(path).name.casefold()
        slot["stem"] = re.sub(r"[-_](?:crop|resize|small|thumb|w\d+|\d+x\d+)$", "",
                              PurePosixPath(slot["name"]).stem)
    for a, b in combinations(slots, 2):
        if a["parent_id"] == b["slot_id"] or b["parent_id"] == a["slot_id"]:
            reason = "declared_derivative"
        elif a["capture_id"] == b["capture_id"]:
            reason = "shared_capture"
        elif a["name"] and a["name"] == b["name"]:
            reason = "same_filename"
        elif a["stem"] and a["stem"] == b["stem"]:
            reason = "possible_derivative"
        else:
            continue
        duplicates.append(dict(slots=[a["slot_id"], b["slot_id"]], reason=reason))
    return dict(matches=matches, duplicates=duplicates)


def _supported(db, event_id, view_id):
    return one(db, """SELECT * FROM evidence_dispositions WHERE event_id=? AND view_id=?
                      AND status='matched'""", text(event_id), text(view_id))


def record_order(db, event_id, order_id, *, before_view, after_view, source_id, locator,
                 kind, reviewer, basis, status="supported", alternative=None, expected_revision=0):
    """A sourced precedence claim, not necessarily adjacent or undisputed."""
    with atomic(db):
        before, after = [_supported(db, event_id, v) for v in (before_view, after_view)]
        if before["appearance_id"] == after["appearance_id"] or any(
                r["role"] != "walk" for r in (before, after)):
            raise ValueError("Order requires two distinct primary walks")
        previous = db.execute("""SELECT coalesce(max(revision),0) FROM evidence_orders
                                 WHERE event_id=? AND order_id=?""",
                              (event_id, text(order_id))).fetchone()[0]
        new = revision(previous, expected_revision)
        db.execute("""INSERT INTO evidence_orders
            (event_id,order_id,revision,kind,status,source_id,locator,before_view,before_revision,
             after_view,after_revision,basis,reviewer,alternative) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (event_id, order_id, new, text(kind), text(status), text(source_id), text(locator),
                    before_view, before["match_revision"], after_view, after["match_revision"],
                    text(basis), text(reviewer), _optional(alternative)))
        return new


def assess(db, event_id, target_id, view_id, *, visibility, reviewer, cue, adequate=None,
           measurable=None, alternative=None, limitation=None, next_evidence=None, expected_revision=0):
    """Review diagnostic coverage for one declared opportunity and one matched view."""
    with atomic(db):
        match = _supported(db, event_id, view_id)
        one(db, """SELECT 1 FROM evidence_targets WHERE event_id=? AND target_id=?
                   AND appearance_id=?""", event_id, text(target_id), match["appearance_id"])
        if any(v is not None and type(v) is not bool for v in (adequate, measurable)):
            raise ValueError("Expected true, false or unknown for adequacy and measurability")
        if visibility == "unexamined" and (adequate is not None or measurable is not None):
            raise ValueError("Unexamined evidence cannot establish adequacy")
        if visibility in ("clear", "partial") and db.execute("""SELECT 1 FROM evidence_views
                WHERE event_id=? AND view_id=? AND usable=0""", (event_id, view_id)).fetchone():
            raise ValueError("Unusable view cannot establish a diagnostic cue")
        if visibility != "clear" and not limitation:
            raise ValueError("Identify the limitation")
        previous = db.execute("""SELECT coalesce(max(revision),0) FROM evidence_assessments
                                 WHERE event_id=? AND target_id=? AND view_id=?""",
                              (event_id, target_id, view_id)).fetchone()[0]
        new = revision(previous, expected_revision)
        db.execute("""INSERT INTO evidence_assessments
            (event_id,target_id,view_id,match_revision,revision,visibility,adequate,measurable,
             cue,alternative,limitation,next_evidence,reviewer) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (event_id, target_id, view_id, match["match_revision"], new, text(visibility),
                    adequate, measurable, text(cue), _optional(alternative), _optional(limitation),
                    _optional(next_evidence), text(reviewer)))
        return new
