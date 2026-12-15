"""D16, D32, D59, D145–146, D169–174. Revision-pinned comparisons only."""

from .. import observations as obs
from ..observations.storage import atomic, one, text, token
from .checks import names
from .operations import BUILT_IN
from .pairs import _check_rule, _reading


def _participants(row):
    return [p["entity_id"] for p in row["participants"]] or [row["entity_id"]]


def _endpoint(row):
    return {key: row[key] for key in ("revision_id", "appearance_id", "entity_id", "region",
                                      "side", "state_id", "feature_id", "rule_revision", "basis",
                                      "qualifier", "status",
                                      "value", "stage")} | {"participants": _participants(row)}


def _ordinal(db, row):
    return one(db, """SELECT ordinal FROM evidence_states WHERE event_id=?
               AND appearance_id=? AND state_id=?""",
               (row["event_id"], row["appearance_id"], row["state_id"]),
               "An earlier state needs established state IDs")["ordinal"]


def _intervals(db, row):
    """Continuous, supported clip or frame intervals, grouped by subject track."""
    intervals = {}
    for link in row["evidence"]:
        if (link["start_ms"] is None or link["role"] != "support"
                or link["visibility"] != "clear" or link["match_role"] == "replay"):
            continue
        slot = one(db, "SELECT edit FROM evidence_slots WHERE event_id=? AND slot_id=?",
                   (row["event_id"], link["slot_id"]), "Missing slot")
        if slot["edit"] != "continuous":
            continue
        key = (link["source_id"], link["capture_id"], link["capture_subject"])
        start, end = link["start_ms"], link["end_ms"] or link["start_ms"]
        if key in intervals:
            left, right = intervals[key]
            start, end = min(start, left), max(end, right)
        intervals[key] = start, end
    return intervals


def _transition(db, earlier, action, later):
    if later["feature_id"] not in {
            "layering", "bag_support", "garments_bag_placement", "styling_edges",
            "styling_scrunching", "styling_cuff_turn", "styling_tuck", "styling_partial_tuck",
            "styling_fastening", "styling_wrapped", "styling_tied", "styling_threaded",
            "styling_role", "styling_orientation"}:
        raise ValueError("Pin a wearing arrangement before and after the intervention")
    if (action["feature_id"] != "styling_action" or action["status"] != "present"
            or action["entity_id"] not in _participants(later)):
        raise ValueError("Expected a witnessed manipulation of this participant")
    for key in ("appearance_id", "subject_id", "region", "side", "stage"):
        if action[key] != later[key]:
            raise ValueError("Action must match the endpoint scope")
    left, middle, right = (_ordinal(db, row) for row in (earlier, action, later))
    if middle is None or not left < middle < right:
        raise ValueError("The transition must be between the observed states")
    for key in ("feature_id", "qualifier", "rule_revision"):
        if earlier[key] != later[key]:
            raise ValueError("Test the same proposition before and after the intervention")
    if (earlier["status"], earlier["value"]) == (later["status"], later["value"]):
        raise ValueError("No resolved change between these endpoints")
    start, change, end = (_intervals(db, row) for row in (earlier, action, later))
    if not any(start[k][1] < change[k][0] < change[k][1] < end[k][0]
               for k in start.keys() & change.keys() & end.keys()):
        raise ValueError("Verify ordered before, moving transition and after on one continuous track")


def _contribution(db, event, pin, target, kind):
    row = obs.detail(db, event, pin)
    if (not row["current"] or row["kind"] != "observation" or row["status"] != "present"
            or row["stage"] != target["stage"] or row["appearance_id"] != target["appearance_id"]
            or row["state_id"] != target["state_id"] or row["side"] != target["side"]
            or row["region"] != target["region"] or not set(_participants(row)) <= set(_participants(target))):
        raise ValueError("A contribution needs a current, supported reading in the target scope")
    feature = row["feature_id"]
    _check_rule(row["rule"])
    if row["rule"]["previous"] is not None:
        raise ValueError("Reconcile revised contribution rules before comparison")
    if kind == "design":
        if (feature not in ("styling_operation", "garments_transformation")
                or not row["value"] or row["value"].replace(" ", "_") not in BUILT_IN):
            raise ValueError("Require evidence for the built-in change")
    elif kind == "presentation":
        if feature not in ("styling_role", "styling_orientation"):
            raise ValueError("Require demonstrated wearing or an evidenced change of use")
    elif kind == "motion":
        if feature != "styling_motion" or not any(a < b for a, b in _intervals(db, row).values()):
            raise ValueError("Movement requires a supported interval on this track")
    elif kind == "capability":
        if feature != "styling_capability" or row["basis"] != "claim":
            raise ValueError("A possible configuration needs an item-specific source")
    elif kind == "reported_operation":
        if feature != "garments_reported_transformation" or row["basis"] != "claim":
            raise ValueError("Require an item-specific reported operation")
    return _endpoint(row)


@atomic
def derive_transformation(db, event_id, result_id, *, author, target, reference, reference_kind,
                          selection, alignment, start, retained, change, effect, alternative,
                          dimension, direction, magnitude, baseline=None, transition=None,
                          design=None, presentation=None, motion=None, capability=None, reported_operation=None,
                          unassessable=None, challenges=(), previous=None, run_id=None):
    """Save a draft comparison with explicit reference, limits and evidence roles.

    target, baseline, transition and contribution arguments are revision
    tokens. For an analytical archetype, define start and omit baseline.
    For an observed change of wearing, supply a distinct intervening state
    with a witnessed action. Without it, preserve the contrast only.
    A magnitude can describe a qualitative change or state why not measurable.
    The caller supplies the alignment and interpretation. No inferred intent,
    development history, order across looks or design-family assignment.
    """
    text(reference, reference_kind, selection, alignment, start, retained, change, effect,
         alternative, dimension, direction, magnitude)
    if dimension not in ("component", "execution", "presentation", "motion", "composition"):
        raise ValueError("Name the dimension being compared")
    if reference_kind not in ("archetype", "earlier_state", "appearance", "configuration", "documented_object"):
        raise ValueError("Unknown reference type")
    if unassessable is not None:
        names(unassessable)
    if motion is not None:
        token(motion)
    later = _reading(db, event_id, target)
    if later["status"] not in ("present", "absent") or not later["state_id"]:
        raise ValueError("The target must be a resolved, state-specific observation")
    support, references = [target], []
    before = None
    if reference_kind == "archetype":
        if baseline is not None:
            raise ValueError("An analytical archetype is defined, not observed")
    elif reference_kind == "documented_object":
        source = obs.detail(db, event_id, baseline)
        if not source["current"] or source["kind"] != "claim" or source["scope"] != "entity":
            raise ValueError("Pin a current object-specific statement")
        references.append(baseline)
        before = dict(revision_id=baseline, entity_id=source["entity_id"], basis="claim")
    else:
        earlier = _reading(db, event_id, baseline)
        if (target == baseline or earlier["status"] not in ("present", "absent")
                or earlier["stage"] != later["stage"]):
            raise ValueError("Specify a separate, resolved reference at the same review stage")
        if reference_kind == "earlier_state":
            for key in ("entity_id", "region", "side", "appearance_id"):
                if earlier[key] != later[key]:
                    raise ValueError("Match participants and location for a state change")
            first, last = _ordinal(db, earlier), _ordinal(db, later)
            if first is None or last is None or first >= last:
                raise ValueError("Establish the direction of the state comparison")
        before = _endpoint(earlier)
        references.append(baseline)
    if transition is not None:
        if reference_kind != "earlier_state":
            raise ValueError("An intervention needs an earlier observation of this participant")
        _transition(db, earlier, _reading(db, event_id, transition), later)
        support.append(transition)

    if later["feature_id"] == "styling_motion" and later["status"] == "present":
        if motion is not None and motion != target:
            raise ValueError("Do not substitute an unrelated movement revision")
        motion = target
    contributions = {}
    for kind, pin in (("design", design), ("presentation", presentation),
                      ("motion", motion), ("capability", capability), ("reported_operation", reported_operation)):
        if pin is not None:
            contributions[kind] = _contribution(db, event_id, pin, later, kind)
            if pin not in support:
                support.append(pin)
    if dimension == "motion" and "motion" not in contributions:
        raise ValueError("An instantaneous reading cannot establish movement")
    if transition is not None:
        contributions["presentation"] = dict(action_revision=transition,
                                              wearing=contributions.get("presentation"))
    if not isinstance(challenges, (list, tuple)):
        raise ValueError("Use revision tokens for challenges")
    for pin in challenges:
        token(pin)
    all_pins = support + references + list(challenges)
    if len(all_pins) != len(set(all_pins)):
        raise ValueError("An input cannot play competing roles")
    origin = [kind for kind in contributions if kind in ("design", "presentation", "motion")]
    payload = dict(stage="draft", reference=reference, reference_kind=reference_kind,
                   selection=selection, alignment=alignment, start=start, baseline=before,
                   target=_endpoint(later), retained=retained, change=change, effect=effect,
                   direction=direction, magnitude=magnitude, dimension=dimension,
                   alternative=alternative, unassessable=unassessable or [],
                   relationship="demonstrated_reconfiguration" if transition else "analytical_comparison",
                   contributions=contributions, origin=origin or ["unresolved"])
    return obs.derive(db, event_id, "transformation", result_id, scope=later["region"],
                      payload=payload, inputs=support, references=references, challenges=challenges,
                      author=author, method="styling-comparison-v1", origin="software",
                      reason="Draft comparison against the stated reference.",
                      previous=previous, run_id=run_id)
