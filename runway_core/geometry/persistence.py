"""Bind a calculated single-view quantity to current, scoped Phase 3 drafts."""

from .. import observations as obs
from ..observations.definitions import EDITION
from ..observations.storage import atomic, token
from .assessment import FEATURES
from .measurements import fields, measure


_ANCHORS = {"geometry_" + k for k in (
    "silhouette", "emphasis", "shape", "fullness", "projection", "structure",
    "waist", "length", "line", "stitching", "join", "shaping", "folds", "frill",
    "component", "opening", "edge", "finish",
)}


@atomic
def derive_measurement(db, result_id, kind, scope, marks, *, readings, author, reason,
                       alternatives=None, previous=None, run_id=None):
    """Calculate, check one supporting draft pin per role and persist, or fail.

    The scope uses canonical subject IDs, the exact photograph or frame slot
    ID in scope["frame"], and a state established on that view.
    Only clear visual geometry drafts for the same event, appearance, view,
    state, region and side can supply a boundary. Landmark placements, layer
    names, pose and camera judgments are caller-supplied. This is a software
    derivation from drafts, never an adjudication.
    """
    result = measure(kind, scope, marks, alternatives=alternatives)
    if not result["valid"]:
        raise ValueError("Invalid projection: " + ", ".join(result["reasons"]))
    fields(readings, marks)
    event = scope["event_id"]
    subject = obs.entity(db, event, scope["subject_id"])
    if subject["kind"] != "subject" or subject["appearance_id"] != scope["appearance_id"]:
        raise ValueError("Mismatched canonical subject")
    for role, revision in readings.items():
        token(revision)
        r = obs.detail(db, event, revision)
        if (r["kind"] != "observation" or not r["current"] or r["stage"] != "draft"
                or r["basis"] != "visual" or r["status"] != "present"
                or r["feature_id"] not in _ANCHORS or r["rule"]["previous"] is not None
                or r["rule"]["methodology"] != EDITION
                or r["rule"]["definition"] != FEATURES[r["feature_id"]]):
            raise ValueError("Expected a current supported geometry draft under an original rule")
        if (role == "waist" and marks[role]["selection"] == "local_minimum"
                and (r["feature_id"] != "geometry_waist"
                     or "geometric" not in (r["value"] or "").split(", "))):
            raise ValueError("A local minimum needs the geometric waist reading")
        if (r["entity_id"] != marks[role]["entity_id"]
                or any(r[k] != scope[k] for k in ("appearance_id", "region", "side", "state_id"))
                or (r["entity_kind"] != "appearance"
                    and (r["subject_id"] or r["entity_id"]) != scope["subject_id"])):
            raise ValueError("Mismatched measurement scope")
        if not any(link["visibility"] == "clear" and link["role"] == "support"
                   and all(link[k] == scope[k] for k in ("source_id", "view_id", "match_revision"))
                   for link in r["evidence"]):
            raise ValueError("Expected the exact supporting view and match revision")
    view = db.execute("""SELECT v.angle, s.width, s.height, s.phase, s.kind, s.slot_id
        FROM evidence_views v JOIN evidence_slots s USING(event_id,slot_id)
        WHERE v.event_id=? AND v.view_id=?""", (event, scope["view_id"])).fetchone()
    angle = {"left_profile": "side", "right_profile": "side", "oblique": "three_quarter"}.get(
        scope["orientation"], scope["orientation"])
    if view[4] == "clip" or view[5] != scope["frame"]:
        raise ValueError("Pin the exact slot of the photograph or frame")
    if (view[0] in {"front", "back", "side", "three_quarter"} and view[0] != angle
            or view[3] is not None and view[3] != scope["phase"]
            or view[4] in {"frame", "photo", "detail"} and any(
                v is not None and v != actual for v, actual in zip(view[1:3], scope["resolution"]))):
        raise ValueError("Projection differs from registered view metadata")
    payload = dict(result["payload"], reading_revisions=readings, stage="draft")
    return obs.derive(db, event, "measurement", result_id, scope=scope["entity_id"],
                      inputs=list(dict.fromkeys(readings[k] for k in sorted(readings))),
                      payload=payload, author=author, reason=reason, origin="software",
                      method="geometry-projection-v1", previous=previous, run_id=run_id)
