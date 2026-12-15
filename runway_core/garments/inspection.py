"""Helpers for D28, D33 and D34. No look-level rollups or automatic review."""

from .core import Check, PART, absent, definition, present, uncertain
from .. import evidence, observations as obs
from ..observations.readings import STATUSES
from ..observations.storage import text


def side_presence(rule, data, basis):
    if data.get("bounded_object") and data.get("located_on_side"):
        if data.get("bare"):
            raise ValueError("Reconcile conflicting presence readings on this side")
        return present("Object visible", "A distinguishable object is localized on this side.")
    if data.get("bare") and data.get("whole_region_checked") and not data.get("bounded_object"):
        return absent("Full region inspected and confirmed bare on this side.",
                      "The scoped object is excluded on this side.")
    return uncertain(rule)


CHECKS = {
    "garments_side_presence": Check(
        definition("Visible object on one side", "Paired objects",
                   "Is the specified object visible on this side?", "D19 D27 D28 D33 D34",
                   "One eligible side for the specified object and state",
                   "Locate an object with distinct boundaries in the correct region and orientation.",
                   ["Occlusion", "Adjacent trim"], "Keep image side if wearer orientation is unresolved.",
                   negative="Inspect this entire region and establish that it is bare.",
                   entities=PART + ("subject",), exclusions=["Matching opposite side", "Blank draft"]),
        dict(bounded_object=bool, located_on_side=bool, bare=bool, whole_region_checked=bool),
        side_presence),
}


def compare_sides(sides, *, orientation, attribute=None, comparable=False):
    """Compare already scoped side_presence answers for one wearer, object and state.

    Supply keys left/right in the declared frame. A missing side remains
    unsupplied, without an inferred inspection or physical counterpart.
    Optional attribute maps use comparable descriptions of one specified
    trait. Equality is limited to that trait. This does not identify a set.
    """
    if (orientation not in ("wearer", "image") or not isinstance(sides, dict)
            or set(sides) - {"left", "right"} or type(comparable) is not bool):
        raise ValueError("Supply left/right answers in one orientation")
    scope = None
    for side, row in sides.items():
        if not isinstance(row, dict) or row.get("status") not in STATUSES:
            raise ValueError("Expected a D38 reading per supplied side")
        if "feature_id" in row:
            if (row["feature_id"] != "garments_side_presence" or row.get("side") != side
                    or row.get("basis") != "visual" or orientation != "wearer"
                    or not row.get("current", True)):
                raise ValueError("Expected current visual presence readings on the stated wearer sides")
            fields = ("event_id", "appearance_id", "state_id", "region", "qualifier",
                      "rule_revision", "stage")
            if not all(k in row for k in fields):
                raise ValueError("Incomplete side reading scope")
            key = tuple(row[k] for k in fields)
        else:
            key = ()
        if scope is not None and scope != key:
            raise ValueError("Side readings differ in scope")
        scope = key
        if row["status"] == "absent":
            text(row.get("negative_coverage"))
    if attribute is not None:
        if not isinstance(attribute, dict) or set(attribute) - sides.keys():
            raise ValueError("Attributes must name supplied sides")
        for side, value in attribute.items():
            text(value)
            if sides[side]["status"] != "present":
                raise ValueError("Cannot assign an attribute to an unestablished side")
    statuses = {side: sides.get(side, {}).get("status") for side in ("left", "right")}
    observed = list(statuses.values())
    pattern, match = "unresolved", None
    if observed.count("present") == 2:
        pattern = "both visible"
        if comparable and attribute and len(attribute) == 2:
            match = attribute["left"] == attribute["right"]
    elif "present" in observed and "absent" in observed:
        pattern = "one-sided"
    elif observed.count("absent") == 2:
        pattern = "both inspected bare"
    return dict(orientation=orientation, sides=statuses, pattern=pattern, attribute_match=match)


def review_checks(db, event_id, revision_id, *, usable, reference=None):
    """D33–D34, one visual obs.detail draft. No accuracy estimate is produced.

    Count contributing captures once, keeping the view pins. A detail in a
    different region cannot be credited here. 'usable' is an independent
    judgment about diagnostic evidence, not inferred from answer status.
    Optional reference is a pinned adjudication revision of the same question.
    An independent evaluator must establish its provenance and comparability.
    """
    reading = obs.detail(db, event_id, revision_id)
    if (reading.get("basis") != "visual"
            or reading.get("stage") != "draft" or reading.get("current") is not True
            or reading.get("status") not in STATUSES or type(usable) is not bool):
        raise ValueError("Supply a current visual draft and diagnostic usability judgment")
    pins = sorted({(r["view_id"], r["match_revision"]) for r in reading["evidence"]})
    captures = {r["capture_id"] for r in reading["evidence"]}
    # A view can be available without showing this particular feature.
    # Only linked evidence counts toward the draft's cited captures.
    views, withheld = [], []
    for row in evidence.records(db, event_id):
        if row["proposed_appearance"] != reading["appearance_id"]:
            continue
        info = {k: row[k] for k in ("view_id", "match_revision", "source_id", "position",
                                   "photographer", "source_credit", "capture_id", "kind",
                                   "angle", "state_id", "status", "usable")}
        info["cited"] = (row["view_id"], row["match_revision"]) in pins
        if (row["appearance_id"] == reading["appearance_id"] and row["usable"] == 1
                and row["state_id"] == reading["state_id"]):
            views.append(info)
        else:
            withheld.append(info)
    status = reading["status"]
    resolved = status in ("present", "absent")
    agreement = specificity = None
    if reference is not None:
        reference = obs.detail(db, event_id, reference)
        scope = ("event_id", "appearance_id", "entity_id", "state_id", "region", "side",
                 "basis", "feature_id", "rule_revision", "qualifier", "family_id")
        if (reference.get("current") is not True
                or reference.get("stage") != "adjudication" or reference.get("origin") != "human"
                or any(k not in reference or reference[k] != reading[k] for k in scope)
                or reference.get("status") not in STATUSES):
            raise ValueError("Reference must be a current human adjudication of this question")
        if resolved and reference["status"] in ("present", "absent"):
            agreement = status == reference["status"]
            if status == reference["status"] == "present" and reading["value"] and reference["value"]:
                specificity = reading["value"] == reference["value"]
    return dict(feature_id=reading["feature_id"], revision_id=reading["revision_id"],
                view_pins=[list(pin) for pin in pins], distinct_captures=len(captures), usable=usable,
                available_views=views, withheld_views=withheld,
                detail_available=any(v["kind"] == "detail" for v in views),
                region=reading["region"], side=reading["side"],
                examined=status != "not_examined", resolved=resolved, status=status,
                agreement=agreement, exact_value_match=specificity,
                seek="Check full context and matched details, including omitted regions.")


def object_map(db, event_id, subject_id, *, state_id=None):
    """D14–D18, D26. Inspect one wearer's current visual object drafts.

    Read-only. Keep the existing identifiers, parent chains and relationship
    participants. A physical anchor alone cannot establish an item. Group
    multiple component and form drafts under their known owner without
    counting views, sets, operations, or unverified candidates as objects.
    This is a review aid, not the adjudicated population for measurement.
    """
    from . import FEATURES

    wearer = obs.entity(db, event_id, subject_id)
    if wearer["kind"] != "subject":
        raise ValueError("Expected the appearance's wearer")
    look = wearer["appearance_id"]
    if state_id is not None:
        text(state_id)
        if not db.execute("""SELECT 1 FROM evidence_states
                WHERE event_id=? AND appearance_id=? AND state_id=?""",
                          (event_id, look, state_id)).fetchone():
            raise ValueError("Unknown state for this appearance")
    entries = {}
    for row in obs.current(db, event_id, appearance_id=look):
        if row["state_id"] != state_id or row["feature_id"] not in FEATURES:
            continue
        record = obs.detail(db, event_id, row["revision_id"])
        if record["subject_id"] != subject_id and record["entity_id"] != subject_id:
            continue
        if (record["rule"]["previous"] is not None or
                record["rule"]["definition"] != FEATURES[row["feature_id"]]):
            raise ValueError("Compare revised rules before combining drafts")
        entity = record["entity_id"]
        entry = entries.setdefault(entity, dict(
            kind=record["entity_kind"], parent_id=record["parent_id"],
            participants=[p["entity_id"] for p in record["participants"]], readings=[]))
        entry["readings"].append({k: row[k] for k in (
            "revision_id", "feature_id", "rule_revision", "region", "side", "qualifier", "status", "value")})

    owners, unresolved = {}, []
    for key, entry in entries.items():
        if entry["kind"] in ("subject", "relationship"):
            continue
        node = obs.entity(db, event_id, key)
        while node["parent_id"] is not None:
            node = obs.entity(db, event_id, node["parent_id"])
        owner = node["entity_id"] if node["kind"] == "physical_item" else None
        entry["physical_anchor"] = owner
        boundary = [r for r in entries.get(owner, {}).get("readings", [])
                    if r["feature_id"] == "garments_independence"]
        if boundary and all(r["status"] == "present" for r in boundary):
            owners.setdefault(owner, []).append(key)
        else:
            unresolved.append(key)
    return dict(event_id=event_id, appearance_id=look, subject_id=subject_id, state_id=state_id,
                stage="draft", entries=entries, proposed_owner_groups=owners,
                unresolved_owner=unresolved)
