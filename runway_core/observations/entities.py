"""Anchors can be named before their identity, connection or membership is settled."""

from .definitions import EDITION
from .registry import KINDS, rule
from .storage import append, atomic, dump, one, text


def entity(db, event_id, entity_id):
    text(event_id, entity_id)
    return one(db, "SELECT * FROM obs_entities WHERE event_id=? AND entity_id=?",
               (event_id, entity_id), "Unknown entity in this event")


@atomic
def add_entity(db, event_id, appearance_id, entity_id, kind, label, *,
               subject_id=None, parent_id=None):
    """Only assign parent_id for known ownership. Test a possible join separately."""
    text(event_id, appearance_id, entity_id, kind, label)
    if kind not in KINDS - {"relationship"}:
        raise ValueError("Use add_relationship for a relation between participants")
    if subject_id is not None:
        text(subject_id)
    if parent_id is not None:
        text(parent_id)
    db.execute("INSERT INTO obs_entities VALUES (?,?,?,?,?,?,?)",
               (event_id, appearance_id, entity_id, kind, label, subject_id, parent_id))
    return entity_id


@atomic
def add_relationship(db, event_id, relationship_id, predicate, participants):
    """Register the question, e.g. layering [outer, inner]. This asserts no answer."""
    text(event_id, relationship_id, predicate)
    if predicate == "family_membership" or "relationship" not in rule(db, predicate)["definition"]["entities"]:
        raise ValueError("A relationship needs a relationship feature")
    if not isinstance(participants, (list, tuple)) or len(participants) < 2:
        raise ValueError("Provide at least two participants")
    text(*participants)
    if len(set(participants)) != len(participants):
        raise ValueError("Participants must be distinct")
    if predicate in {"layering", "interaction", "attachment"} and len(participants) != 2:
        raise ValueError("This question addresses one pair")
    if predicate == "attachment":
        participants = sorted(participants)
    members = [entity(db, event_id, key) for key in participants]
    if any(m["kind"] in ("appearance", "relationship") for m in members):
        raise ValueError("Expected a wearer or a localized participant")
    subjects = {m["subject_id"] or m["entity_id"] for m in members}
    if len(subjects) != 1 or len({m["appearance_id"] for m in members}) != 1:
        raise ValueError("Relationships require the same wearer and appearance")
    appearance = members[0]["appearance_id"]
    db.execute("INSERT INTO obs_entities VALUES (?,?,?,'relationship',?,?,NULL)",
               (event_id, appearance, relationship_id, predicate, subjects.pop()))
    db.executemany("INSERT INTO obs_participants VALUES (?,?,?,?,?)",
                   [(event_id, appearance, relationship_id, n, key)
                    for n, key in enumerate(participants)])
    db.execute("INSERT INTO obs_relationships VALUES (?,?,?,?)",
               (event_id, relationship_id, predicate, dump(participants)))
    return relationship_id


@atomic
def add_family(db, event_id, family_id, *, scope, principle, level="family", parent_id=None):
    """D169. Defining a group does not assign members. Use family_membership readings."""
    text(event_id, family_id, scope, principle, level)
    if level == "variant" and parent_id is None:
        raise ValueError("Name the base design of this variant")
    if parent_id is not None:
        text(parent_id)
        parent = one(db, "SELECT level FROM obs_families WHERE event_id=? AND family_id=?",
                     (event_id, parent_id), "Unknown family")
        if (parent["level"], level) not in {("family", "base_design"), ("base_design", "variant")}:
            raise ValueError("Expected family, base design, then variant")
    db.execute("INSERT INTO obs_families VALUES (?,?,?,?,?,?)",
               (event_id, family_id, level, scope, principle, parent_id))
    return family_id


@atomic
def add_claim(db, event_id, claim_id, *, source_id, locator, statement, scope, author, reason,
              appearance_id=None, entity_id=None, previous=None, method="attribution-v1",
              origin="unspecified", methodology=EDITION, run_id=None,
              region=None, side=None, state_id=None):
    """Store a source's own assertion at its exact scope, separately from a visual reading."""
    text(event_id, claim_id, source_id, locator, statement, scope)
    for field in (appearance_id, region, side, state_id):
        if field is not None:
            text(field)
    if entity_id is not None:
        text(entity_id)
        if entity(db, event_id, entity_id)["kind"] == "appearance":
            raise ValueError("Use appearance scope for an appearance claim")
    revision = append(db, event_id, "claim", dump([claim_id]), claim_id, previous, author,
                      origin, method, methodology, reason, run_id)
    db.execute("INSERT INTO obs_claims VALUES (?,?,?,?,?,?,?,?,?,?,?)",
               (event_id, revision, scope, appearance_id, entity_id, source_id, locator, statement,
                region, side, state_id))
    return revision
