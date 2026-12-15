"""Bind media to a source before opening it. Never resolve an arbitrary model-supplied path."""

import hashlib
from pathlib import Path
import re
from urllib.parse import urlsplit

from .. import evidence
from ..observations.storage import one, token


def permissions(db, event, source, *actions):
    return {action: evidence.require_use(db, event, source, action)["revision"]
            for action in actions}


def verify(data, digest):
    if not isinstance(data, bytes) or not data:
        raise ValueError("Empty or invalid media")
    if digest is not None and hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Media SHA-256 mismatch")
    return data


def local_file(path, digest):
    if not digest or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Register a SHA-256 for local media")
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise ValueError("Expected a registered local file")
    return verify(path.read_bytes(), digest)


def https(url):
    parts = urlsplit(url)
    if (parts.scheme != "https" or not parts.hostname or parts.username is not None
            or parts.fragment or any(c.isspace() for c in url)):
        raise ValueError("Expected a registered HTTPS asset URL")
    return url


def legacy_binding(db, look, image):
    """Authorize the exact legacy publisher photograph, without asserting a look match.

    Original URLs in a legacy_packet can lack a digest. A local file always
    needs both a registered path and a digest. No URL-only local overrides.
    """
    event = look["show_id"]
    one(db, "SELECT 1 FROM looks WHERE show_id=? AND number=? AND url=? AND image=?",
        (event, look["number"], look["url"], look["image"]), "Legacy source changed. Retry suggest.")
    slot = one(db, """SELECT s.*,src.availability FROM evidence_slots s
        JOIN evidence_sources src USING(event_id,source_id)
        WHERE event_id=? AND s.locator=? AND asset_url=? AND s.position=?
        AND kind='photo' AND src.medium='photo'""",
               (event, look["url"], look["image"], str(look["number"])),
               "Register one exact source photograph for this show, position and URL")
    if slot["availability"] in ("unavailable", "inadequate"):
        raise ValueError("Unavailable or inadequate photograph")
    view = one(db, """SELECT v.view_id,v.usable,d.status,d.match_revision
        FROM evidence_views v JOIN evidence_dispositions d USING(event_id,view_id)
        WHERE v.event_id=? AND v.slot_id=?""", (event, slot["slot_id"]),
               "Legacy suggest requires one subject in the photograph")
    if view["usable"] == 0 or view["status"] in ("disputed", "rejected"):
        raise ValueError("Unusable or disputed legacy photograph")
    if image is not None and (not slot["local_path"] or str(Path(image).absolute()) != slot["local_path"]):
        raise ValueError("Local file does not match the registered photograph")
    https(slot["asset_url"])
    rights = permissions(db, event, slot["source_id"], "automated_analysis",
                         "storage" if image is not None else "retrieval")
    return slot, view, rights


def view_binding(db, event, appearance, state, view_id, revision):
    """Return the current scoped view, its lineage and every intended-use pin."""
    token(revision)
    view = one(db, """SELECT m.*,r.state_id,r.role,v.subject_id,v.slot_id,v.angle,
        (SELECT count(*) FROM evidence_views t WHERE t.event_id=v.event_id AND t.slot_id=v.slot_id)
        AS subject_count,
        v.usable,v.limitation FROM evidence_current_matches m
        JOIN evidence_reviews r USING(event_id,view_id,match_revision)
        JOIN evidence_views v USING(event_id,view_id)
        WHERE m.event_id=? AND m.appearance_id=? AND m.view_id=? AND m.match_revision=?
        AND r.state_id IS ?""", (event, appearance, view_id, revision, state),
               "Stale or mismatched view, appearance or state")
    lineage, rights = [], {}
    key = view["slot_id"]
    while key is not None:
        slot = one(db, """SELECT s.*,src.availability,src.version FROM evidence_slots s
            JOIN evidence_sources src USING(event_id,source_id)
            WHERE s.event_id=? AND s.slot_id=? AND s.capture_id=?""",
                   (event, key, view["capture_id"]), "Unknown media ancestor")
        if key in [s["slot_id"] for s in lineage]:
            raise ValueError("Cyclic media lineage")
        lineage.append(slot)
        key = slot["parent_id"]
    asset = lineage[0]
    if view["usable"] != 1 or any(s["availability"] in ("unavailable", "inadequate") for s in lineage):
        return dict(view=view, lineage=lineage, rights=rights, mode="withheld")
    if not asset["sha256"]:
        raise ValueError("Register media SHA-256 before analysis")
    mode = "local" if asset["local_path"] else "retrieval"
    if mode == "retrieval":
        if not asset["asset_url"]:
            raise ValueError("Register a local file or HTTPS asset")
        https(asset["asset_url"])
    for i, slot in enumerate(lineage):
        actions = ["automated_analysis"]
        if i:
            actions.append("derivatives")
        else:
            actions.append("storage" if mode == "local" else "retrieval")
        source = slot["source_id"]
        rights.setdefault(source, {}).update(permissions(db, event, source, *actions))
    return dict(view=view, lineage=lineage, rights=rights, mode=mode)


def read_media(binding, retrieve, *, db):
    """Recheck the exact match, lineage and permissions at the point of use."""
    view = binding["view"]
    current = view_binding(db, view["event_id"], view["appearance_id"], view["state_id"],
                           view["view_id"], view["match_revision"])
    if current != binding or current["mode"] == "withheld":
        raise ValueError("Media binding or permission changed before use")
    asset = binding["lineage"][0]
    if binding["mode"] == "local":
        return local_file(asset["local_path"], asset["sha256"])
    if binding["mode"] != "retrieval" or retrieve is None:
        raise ValueError("No offline retriever for this view")
    return verify(retrieve(asset["asset_url"]), asset["sha256"])
