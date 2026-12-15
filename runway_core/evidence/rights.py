"""An offline decision log. Permission to use one source never transfers."""
from datetime import datetime, timezone

from ._base import atomic, checked, day, one, revision, rows, text


ACTIONS = ("retrieval", "storage", "derivatives", "automated_analysis",
           "training", "evaluation", "publication")


def permissions(db, event_id, source_id):
    """Missing or expired decisions cannot authorize a use. Expiry is inclusive UTC."""
    checked(db)
    one(db, "SELECT source_id FROM evidence_sources WHERE event_id=? AND source_id=?",
        text(event_id), text(source_id))
    result = {key: dict(decision="unknown", revision=0) for key in ACTIONS}
    today = datetime.now(timezone.utc).date()
    for item in rows(db, """SELECT * FROM evidence_permissions
                            WHERE event_id=? AND source_id=? ORDER BY revision""",
                     event_id, source_id):
        if item["expires_on"] and day(item["expires_on"]) < today:
            item["decision"] = "expired"
        result[item["action"]] = item
    return result


def set_permission(db, event_id, source_id, action, decision, *, reviewer, basis,
                   expected_revision, expires_on=None):
    """Record the human's source-specific authorization or restriction and citation."""
    if action not in ACTIONS or decision not in ("allowed", "denied", "unknown"):
        raise ValueError("Unknown permission action or decision")
    if expires_on is not None:
        day(expires_on)
    with atomic(db):
        previous = permissions(db, event_id, source_id)[action]["revision"]
        new = revision(previous, expected_revision)
        db.execute("""INSERT INTO evidence_permissions
                      (event_id,source_id,action,revision,decision,reviewer,basis,expires_on)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (event_id, source_id, action, new, decision, text(reviewer), text(basis), expires_on))
        return new


def require_use(db, event_id, source_id, action):
    """Fail closed. Call separately for every intended operation and affected source."""
    entry = permissions(db, event_id, source_id).get(text(action))
    if not entry or entry["decision"] != "allowed":
        raise PermissionError(f"No current permission for {action} on {source_id}")
    return entry
