"""Pin the rights needed to resolve every blind packet in a frozen sample."""

from .. import evidence
from ..observations.storage import atomic, rows


@atomic
def permissions(db, event_id, prediction_pins):
    """Check the same sources as observations.packet_key, before issuing tokens."""
    from . import _checked

    if not isinstance(prediction_pins, list) or not prediction_pins:
        raise ValueError("Expected prediction pins for a frozen sample")
    sample = set()
    for pin in prediction_pins:
        frozen = _checked(db, event_id, pin, "predictions")["payload"]
        sample.update(frozen["appearances"])

    revisions = {}

    def revision(source, action):
        key = (source, action)
        if key not in revisions:
            revisions[key] = evidence.require_use(db, event_id, source, action)["revision"]
        return revisions[key]

    # A crop can be the only matched view. Its original and every intermediate
    # source still need their own permissions, even if absent from the packet.
    views = {}
    for row in rows(db, """SELECT m.appearance_id,m.view_id,m.match_revision,s.source_id,
                                  a.ancestor_id,p.source_id AS ancestor_source
        FROM evidence_current_matches m
        JOIN evidence_views v USING(event_id,view_id)
        JOIN evidence_slots s USING(event_id,slot_id)
        LEFT JOIN evidence_ancestors a USING(event_id,view_id)
        LEFT JOIN evidence_views u ON u.event_id=m.event_id AND u.view_id=a.ancestor_id
        LEFT JOIN evidence_slots p ON p.event_id=m.event_id AND p.slot_id=u.slot_id
        WHERE m.event_id=? AND v.usable IS NOT 0 ORDER BY m.view_id,a.ancestor_id""", (event_id,)):
        if row["appearance_id"] not in sample:
            continue
        ancestor, source = row.pop("ancestor_id"), row.pop("ancestor_source")
        view = row["view_id"]
        if view not in views:
            views[view] = dict(row, evaluation=revision(row["source_id"], "evaluation"), ancestors=[])
        if ancestor is not None:
            views[view]["ancestors"].append(dict(
                view_id=ancestor, source_id=source, derivatives=revision(source, "derivatives"),
                evaluation=revision(source, "evaluation")))
    if {v["appearance_id"] for v in views.values()} != sample:
        raise ValueError("Missing reviewable view for a sampled appearance")
    return list(views.values())
