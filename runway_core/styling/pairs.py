"""D135, D148. One interface per pair, role assignment, place and state."""

from .. import observations as obs
from ..observations.definitions import EDITION
from ..observations.storage import atomic, dump, one, text
from .assessments import assess
from .checks import fields, names
from .definitions import FEATURES

_SYMMETRIC = {"styling_strata", "styling_color_match", "styling_contrast", "styling_contact"}
_PAIR = {name for name, rule in FEATURES.items() if rule["entities"] == ["relationship"]}


def _check_rule(saved):
    """Do not apply the shipped cue tests to a locally revised question."""
    feature = saved["feature_id"]
    if feature in FEATURES and (saved["previous"] is not None or saved["methodology"] != EDITION
                                or saved["definition"] != FEATURES[feature]):
        raise ValueError("Reconcile the revised styling rule before using this assessment")
    return saved["rule_revision"]


@atomic
def add_pair(db, event_id, relationship_id, feature_id, participants):
    """Create a Phase 3 pair once. Reuse the ID for every region, side and state.

    Fix the first participant for directed questions. A contrary local order
    is tested against that same direction. This preserves regional reversals
    without creating a duplicate question with the inverse endpoints.
    """
    text(event_id, relationship_id, feature_id)
    if feature_id not in _PAIR or len(names(participants)) != 2:
        raise ValueError("Expected one styling pair")
    _check_rule(obs.rule(db, feature_id))
    if feature_id in _SYMMETRIC:
        participants = sorted(participants)
    inverse = db.execute("""SELECT relationship_id FROM obs_relationships
        WHERE event_id=? AND predicate=? AND endpoints IN (?,?)""",
                         (event_id, feature_id, dump(participants), dump(participants[::-1]))).fetchone()
    if inverse:
        raise ValueError("Reuse existing pair " + inverse[0])
    return obs.add_relationship(db, event_id, relationship_id, feature_id, participants)


def pair_opportunities(db, event_id, feature_id, candidates, *, appearance_id, state_id,
                       region, side, qualifier=""):
    """Assess an explicitly enumerated set of candidate interfaces, without writes.

    Each candidate supplies relationship_id, eligibility, basis and cues.
    Use {} for an unexamined pair. Enumerate hidden eligible pairs too.
    Input completeness and eligibility judgments require independent review.
    Retain contested units separately rather than choosing a denominator.
    """
    text(event_id, feature_id, appearance_id, state_id, region, side)
    if feature_id not in _PAIR or not isinstance(candidates, list):
        raise ValueError("Supply a list for a pair feature")
    revision = _check_rule(obs.rule(db, feature_id))
    if side not in ("left", "right", "both", "central", "unspecified"):
        raise ValueError("Unknown wearer side")
    if qualifier != "":
        text(qualifier)
    if feature_id == "interaction" and not qualifier:
        raise ValueError("Name the projection")
    if feature_id == "styling_asymmetry" and side != "both":
        raise ValueError("A left and right comparison needs both sides")
    one(db, """SELECT 1 FROM evidence_states WHERE event_id=? AND appearance_id=? AND state_id=?""",
        (event_id, appearance_id, state_id), "Unknown state in this appearance")
    result = dict(scope=dict(event_id=event_id, feature_id=feature_id, appearance_id=appearance_id,
                             state_id=state_id, region=region, side=side, qualifier=qualifier,
                             rule_revision=revision),
                  eligible=0, disputed=0, ineligible=0, observable=0, resolved=0, pairs=[])
    seen, attributes = set(), {}
    for candidate in candidates:
        fields(candidate, ("relationship_id", "eligibility", "basis", "cues"))
        key, eligibility, cues = (candidate[k] for k in ("relationship_id", "eligibility", "cues"))
        text(key, eligibility, candidate["basis"])
        if eligibility not in ("eligible", "disputed", "ineligible") or not isinstance(cues, dict):
            raise ValueError("Specify eligibility and scoped cues")
        if "eligibility" in cues or "eligibility_reason" in cues or (eligibility == "ineligible" and cues):
            raise ValueError("State eligibility separately from visibility or assessment")
        entity = obs.entity(db, event_id, key)
        if (entity["kind"] != "relationship" or entity["appearance_id"] != appearance_id
                or entity["label"] != feature_id):
            raise ValueError("Relationship outside this scope")
        pair = [row[0] for row in db.execute("""SELECT entity_id FROM obs_participants
            WHERE event_id=? AND relationship_id=? ORDER BY position""", (event_id, key))]
        identity = tuple(sorted(pair))
        if len(pair) != 2 or identity in seen:
            raise ValueError("Expected one distinct pair, without duplicate inverses")
        seen.add(identity)
        for field in ("attribute", "depth", "scale", "axis", "unit"):
            if field in cues and attributes.setdefault(field, cues[field]) != cues[field]:
                raise ValueError("Use a common comparison for all pairs")
        if eligibility == "ineligible":
            answer = assess(feature_id, dict(eligibility=eligibility, eligibility_reason=candidate["basis"]))
        elif eligibility == "disputed":
            answer = assess(feature_id, dict(cues or {"visibility": "unexamined"},
                                             eligibility=eligibility, eligibility_reason=candidate["basis"]))
        else:
            answer = assess(feature_id, cues)
        result["pairs"].append(dict(relationship_id=key, participants=pair, eligibility=eligibility,
                                    basis=candidate["basis"], answer=answer))
        result[eligibility] += 1
        if eligibility == "eligible":
            result["observable"] += int(answer["status"] in ("present", "absent", "indeterminate", "conflicting"))
            result["resolved"] += int(answer["status"] in ("present", "absent"))
    return result


def _reading(db, event_id, pin):
    reading = obs.detail(db, event_id, pin)
    if (not reading["current"] or reading["kind"] != "observation"
            or reading["basis"] != "visual" or reading["stage"] not in ("draft", "adjudication")):
        raise ValueError("Expected a current visual draft or adjudication")
    _check_rule(reading["rule"])
    return reading


def configuration(db, event_id, pins):
    """Test a conjunction of pinned propositions in one established state.

    Use one stage and, for projected overlap, one common projection.
    This is a diagnostic on supplied readings, never an adjudication.
    """
    if not isinstance(pins, list) or len(pins) < 2:
        raise ValueError("Specify at least two distinct readings")
    readings = [_reading(db, event_id, pin) for pin in pins]
    if len(set(pins)) != len(pins):
        raise ValueError("Duplicate configuration input")
    first = readings[0]
    for key in ("appearance_id", "subject_id", "state_id", "stage"):
        if not first[key] or any(row[key] != first[key] for row in readings):
            raise ValueError("Align appearance, wearer, state and review stage")
    pairs = set()
    for row in readings:
        if row["feature_id"] in _PAIR:
            key = (row["feature_id"], row["region"], row["side"], row["qualifier"],
                   tuple(sorted(p["entity_id"] for p in row["participants"])))
            if len(row["participants"]) != 2 or key in pairs:
                raise ValueError("Keep one proposition per scoped pair")
            pairs.add(key)
    projections = [row for row in readings if row["feature_id"] in
                   ("interaction", "styling_extension", "styling_bag_projection", "styling_framing")]
    if projections:
        common = [{e["view_id"] for e in row["evidence"]
                   if e["role"] == "support" and e["visibility"] == "clear"}
                  for row in readings if row["status"] in ("present", "absent")]
        if common and not set.intersection(*common):
            raise ValueError("No common projection for this configuration")
    states = {row["status"] for row in readings}
    if "not_applicable" in states:
        status = "inapplicable"
    elif "absent" in states:
        status = "excluded"
    elif states == {"present"}:
        status = "supported"
    else:
        status = "unresolved"
    return dict(status=status, inputs=list(pins), appearance_id=first["appearance_id"],
                state_id=first["state_id"], stage=first["stage"])
