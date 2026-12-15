"""Single-event descriptive co-occurrence (Edition 5, D44, D135, D148–152, D175–176).

Pass a fresh collection.build dataset and a JSON request to analyze::

    analyze(dataset, {"left": "a", "right": "b", "unit": "appearance"})
    analyze(dataset, {"left": "end", "right": "bag", "unit": "participant_pair",
                      "pairs": [["end1", "bag1"], ["end2", "bag2"]],
                      "same_view": True, "side": "opposite"})

Use matching frozen measurement units: appearance, physical_item, component,
visible_form, layer, region, side, pair or target. For target and side the
semantic grain must also match. A pair aligns two measured predicates on the
same endpoints, state, region and side. Ordered endpoints retain their roles.
Alternatively participant_pair takes explicit [left member.unit_id, right
member.unit_id] opportunities on localized rosters. These roles follow the
request. Each pair counts once, even for a symmetric comparison. Declare
feasible pairs before inspection. Repeated or reversed pairs are errors.
Eligibility scenario names are local. Shared disputed targets, scoped slots
and matched narrow units must have compatible inclusion decisions.

Appearance and owner membership allow evidence across states. For simultaneous
claims set same_state=True (shared named state or exact same supported view)
or same_view=True. These comparisons use a single compatible witness pair.
Pairs, state-specific targets and same_region=True also require compatible
timing. same_region asks for an identical named location and side label across
participants, distinct from unit='region' for the same registered owner.
Only participant_pair accepts side='same' or 'opposite' (wearer coordinates).
Optional dependency names an additional known definitional link. Set purpose
to 'exploratory' for discovery, default 'systematic'.

The single result's summary.cases link members to summary.slots by left/right
and slot_id. Cells and conditionals describe the individual binary traits on
jointly eligible members. joint applies all requested additional conditions.
joint_share is exact only when all conjunctions resolve. See joint.minimum,
maximum and resolved_share otherwise. A missing opposite roster entry has
unknown joint eligibility and remains in unmatched outside those bounds.
Withheld inputs produce no estimates. Invalid requests or noncurrent inputs
raise ValueError. Rebuild the dataset to check currency after database edits.
"""

from hashlib import sha256
import json
from pathlib import Path

from .comparison import case, summarize
from .roster import OWNERS, Question, align, compatible, key, label


METHOD = "cooccurrence-ed5-v1/sha256:" + sha256(b"".join(
    path.read_bytes() for path in sorted(Path(__file__).parent.glob("*.py")))).hexdigest()


def _validate(request):
    required = {"left", "right", "unit"}
    optional = {"same_view", "same_state", "same_region", "pairs", "side", "dependency", "purpose"}
    if not isinstance(request, dict) or not required <= request.keys() <= required | optional:
        raise ValueError("Specify left, right, unit and only supported comparison options")
    for k in required | ({"dependency"} & request.keys()):
        label(request[k])
    if request["left"] == request["right"]:
        raise ValueError("Specify different question aliases")
    for k in ("same_view", "same_state", "same_region"):
        if type(request.get(k, False)) is not bool:
            raise ValueError("Expected a boolean for " + k)
    if request.get("purpose", "systematic") not in ("systematic", "exploratory"):
        raise ValueError("Choose systematic or exploratory")
    unit = request["unit"]
    if unit == "participant_pair":
        if not isinstance(request.get("pairs"), list):
            raise ValueError("Declare the feasible pairs using member IDs")
        if request.get("same_region") and request.get("side") == "opposite":
            raise ValueError("An exact regional side cannot simultaneously be on opposite sides")
        if "side" in request and request["side"] not in ("same", "opposite"):
            raise ValueError("Compare same or opposite wearer sides")
    elif unit not in OWNERS | {"appearance", "pair", "target", "side"} or {"side", "pairs"} & request.keys():
        raise ValueError("Unsupported unit or participant pair options")


def _dependencies(left, right, request):
    features = {left.payload["feature_id"], right.payload["feature_id"]}
    reasons = []
    if "dependency" in request:
        reasons.append(request["dependency"])
    if len(features) == 1:
        reasons.append("Two selections of the same recorded feature may be definitionally related")
    if features in ({"styling_tuck", "styling_partial_tuck"}, {"beauty_contact", "beauty_support"},
                    {"interaction", "beauty_overlap"}, {"beauty_contact", "styling_contact"},
                    {"surfaces_motif", "surfaces_floral"}, {"surfaces_motif", "surfaces_houndstooth"}):
        reasons.append("The propositions have overlapping definitions")
    revisions = [{s["revision_id"] for s in q.slots.values() if s.get("revision_id") is not None}
                 for q in (left, right)]
    if revisions[0] & revisions[1]:
        reasons.append("A single observation contributes to both questions")
    if "garments_independence" in features and any(
            "independence_pin" in s for q in (left, right) for s in q.slots.values()):
        reasons.append("Physical eligibility itself uses independence evidence")
    return reasons


def _analyze(dataset, request):
    event = label(dataset["event_id"])
    appearances = {label(a) for a in dataset["appearances"]}
    if sorted(appearances) != dataset["appearances"]:
        raise ValueError("Expected sorted, distinct appearance IDs")
    aliases = [request["left"], request["right"]]
    left, right = questions = [Question(dataset["questions"][k], event, appearances) for k in aliases]
    unit = request["unit"]
    compatible(left, right, unit)
    pins = [q.pin for q in questions]
    scenarios = {k: q.scenario for k, q in zip(aliases, questions)}
    timed = (unit in ("pair", "participant_pair") or
             (unit in ("side", "target") and left.grain not in ("appearance", "entity"))
             or request.get("same_region") or request.get("same_state"))
    timing = "same_view" if request.get("same_view") else "same_state_or_view" if timed else "across_states"
    grain = left.grain if unit in ("target", "side", "pair") else unit
    summary = dict(unit=unit, grain=grain, timing=timing, registered_appearances=sorted(appearances),
                   questions=dict(left=left.descriptor, right=right.descriptor),
                   purpose=request.get("purpose", "systematic"), dependence="not_tested",
                   withheld_reason=None)
    limits = [
        "One event and the selected rosters only. Visibility and repeated designs can affect the counts.",
        "Co-presence alone cannot establish interaction, dependence, intent or recurrence in other shows.",
        "Check missed opportunities, participant identity and timing independently before wider use.",
    ]
    withheld = {k: q.withheld for k, q in zip(aliases, questions) if q.withheld}
    if withheld:
        summary.update(withheld_reason=withheld, cells=None, joint=None, joint_share=None,
                       left_given_right=None, right_given_left=None)
        limits.extend(k + " withheld. " + v for k, v in withheld.items())
        support, counterexamples = [], []
        unresolved = sorted({m["appearance_id"] for q in questions for m in q.members.values()})
    else:
        cases = [case(left, right, identity, a, b, participants, request, timing != "across_states")
                 for identity, a, b, participants in align(left, right, request)]
        unmatched = {}
        for k, q in (("left", left), ("right", right)):
            used = {r[k]["unit_id"] for r in cases}
            unmatched[k] = [q.members[i] for i in sorted(q.members.keys() - used)]
        outside = {m["appearance_id"] for rows in unmatched.values() for m in rows
                   if m["status"] != "not_applicable"}
        if any(unmatched.values()):
            limits.append("Unpaired roster members are listed separately outside the joint denominator.")
        if unit == "participant_pair":
            limits.append("Pair eligibility is conditional on the declared list. Pairing alone establishes no contact.")
        if timing == "across_states":
            limits.append("Presence in one unit can span states and views. Simultaneity is untested.")
        else:
            limits.append("The timing check uses matched view IDs and registered states. "
                          "Frame timestamps and within-clip continuity require further evidence.")
        if left.assignment or right.assignment:
            limits.append("Results are conditional on the selected eligibility scenarios. Compare alternatives separately.")
        summary.update(cases=cases, unmatched=unmatched, slots=dict(left=left.slots, right=right.slots),
                       **summarize(cases, request, _dependencies(left, right, request)))
        if not summary["joint"]["eligible"]:
            limits.append("No jointly eligible units. Rates are undefined.")
        if summary["repeated_participants"]:
            limits.append("Shared participants link several pairs. They cannot establish independent repetitions.")
        if unit in OWNERS:
            limits.append("Common ownership may account for the observed combination.")
        limits.extend(summary["contrast_limits"])
        limits.append("Binary cells and directional contrasts concern the constituent traits. "
                      "Differences use jointly classified units. Bounds cover missing classifications only.")
        support = sorted({r["appearance_id"] for r in cases if r["status"] == "present"})
        counterexamples = sorted({r["appearance_id"] for r in cases if r["status"] == "absent"})
        unresolved = sorted(outside | {r["appearance_id"] for r in cases if r["status"] not in
                                       ("present", "absent", "not_applicable")})
    result = dict(module="cooccurrence", method=METHOD, event_id=event, kind="cooccurrence",
                  request=request, question_ids=aliases, pins=pins, scenarios=scenarios,
                  support=support, counterexamples=counterexamples, unresolved=unresolved,
                  summary=summary, limitations=limits)
    result["id"] = "cooccurrence-" + sha256(key(result).encode()).hexdigest()
    return dict(event_id=event, results=[result], limitations=limits)


def analyze(dataset, request):
    """Return one reproducible comparison. Never change either input."""
    try:
        _validate(request)
        return json.loads(key(_analyze(dataset, request)))
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("Incomplete or incompatible co-occurrence input: " + str(exc)) from exc


__all__ = ["analyze"]
