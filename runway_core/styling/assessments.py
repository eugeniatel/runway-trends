"""Pure D38 tests on supplied, scoped cues. No image access or acceptance.

A cue names a reading of the actual interface, e.g. order means physical
order, not projected overlap. True and false flags are explicit assessments.
Omit an unknown cue. Each test returns a supported text value, False for
an observed contrary, or None for incomplete discrimination. Only assess()
turns these into record kwargs, including the check for inspected coverage.
"""

from copy import deepcopy

from ..observations.storage import dump, text
from .checks import check, fields, names, nonnegative, number, positive
from .definitions import FEATURES
from .operations import TESTS, discriminators, operation


def _classification(value):
    text(value)
    if value.casefold() in ("unknown", "unresolved", "hidden", "occluded", "not visible",
                            "unseen", "unclassified", "indeterminate", "not_observable"):
        raise ValueError("Omit unresolved classifications and state the limitation")


def _positions(value):
    if not isinstance(value, dict) or not value:
        raise ValueError("Map each distinct functional position to its observed state")
    for key, state in value.items():
        text(key)
        check(state, "engaged disengaged hidden")


def _landmarks(value):
    if not isinstance(value, dict) or not value:
        raise ValueError("Supply the observed landmark comparisons")
    for key, state in value.items():
        text(key)
        check(state, "match within_variation contradiction hidden uncertain common")


def _samples(value):
    if not isinstance(value, list) or not value:
        raise ValueError("Supply tracked samples")
    last = -1
    for sample in value:
        fields(sample, ("ms", "first", "second", "error"), ("cycle", "phase"))
        if "cycle" in sample or "phase" in sample:
            text(sample.get("cycle"), sample.get("phase"))
        if type(sample["ms"]) is not int or sample["ms"] <= last:
            raise ValueError("Use distinct increasing nonnegative frame times")
        last = sample["ms"]
        number(sample["first"])
        number(sample["second"])
        nonnegative(sample["error"])
        number(sample["first"] - sample["second"])


_CONTROLS = dict(
    visibility="clear partial occluded out_of_frame insufficient_resolution "
               "motion_obscured lighting_obscured conflicting unexamined unavailable",
    eligibility="eligible ineligible disputed", eligibility_reason=text,
    coverage=text, limitation=text, readings=names, alignment_checked=bool,
)
_COLOR = dict(first=_classification, second=_classification, comparable=bool, resolved=bool)
_EDGES = dict(receiver_traced=bool, enters=bool, continuous=bool, exterior_edge=bool,
              convergence=bool, extent="all_inside all_outside mixed unknown")

# Unknown fields fail even on hidden or excluded opportunities.
_SCHEMAS = {
    "layering": dict(boundaries_traced=bool, order="first_outside second_outside separate",
                     order_cue="return oblique reveal depth", projection_only=bool),
    "interaction": dict(same_projection=bool, targets_matched=bool,
                        edge="first_interrupts second_interrupts clear_gap adjacent crossing"),
    "family_membership": dict(defining=names, landmarks=_landmarks, variation=text,
                              competitor=text, aligned=bool, distinguished=bool),
    "styling_strata": dict(two_surfaces=bool, cue="edge overlap reveal projection color continuous"),
    "styling_opening": dict(edges_traced=bool,
                            shape="v slit gap cutout keyhole open_front perforation uninterrupted"),
    "styling_direct_skin": dict(substrate="skin textile other skin_like", anatomical_continuity=bool,
                                covering="uncovered textile openwork sheer mixed"),
    "styling_scrunching": dict(stacked_folds=bool, axial_compression=bool, bend_controlled=bool),
    "styling_cuff_turn": dict(edge="return straight contrast", continuous=bool, successive_turns=bool),
    "styling_tuck": _EDGES,
    "styling_tuck_like": dict(receiver_traced=bool, convergence=bool, disappears=bool, passes_clear=bool),
    "styling_partial_tuck": _EDGES,
    "styling_asymmetry": dict(left=_classification, right=_classification, attribute=text,
                             sides_matched=bool, both_resolved=bool, pose_controlled=bool),
    "styling_edges": dict(both_traced=bool, arrangement="separated meeting crossed overlapping"),
    "styling_fastening": dict(mechanism="button zip hook snap tie buckle other", functional=bool,
                              positions=_positions, complete_route=bool,
                              joined_length=nonnegative, usable_length=positive),
    "styling_extension": dict(first=number, second=number, error=nonnegative, aligned=bool,
                              endpoints_traced=bool, unit=text, reference_span=positive),
    "styling_framing": dict(center_traced=bool, boundaries_matched=bool,
                             position="between outside adjacent"),
    "styling_color_match": dict(_COLOR, depth="family named"),
    "styling_contrast": dict(_COLOR, attribute="lightness hue surface motif chroma", scale=text),
    "styling_bag_projection": dict(first=number, second=number, error=nonnegative, aligned=bool,
                                   endpoints_traced=bool, unit=text, reference_span=positive),
    "styling_contact": dict(depth_resolved=bool, interface="touch gap projected"),
    "styling_wrapped": dict(path_traced=bool, path="around crossing clear"),
    "styling_tied": dict(path_traced=bool, path="knot interlaced crossing unknotted"),
    "styling_threaded": dict(path_traced=bool, path="entry_and_exit adjacent bypass"),
    "styling_role": dict(reference=text, conventional_role=_classification,
                         observed_role=_classification, identity=bool,
                         continuous=bool, use_cue=text, resemblance=text, exclusive_use=bool),
    "styling_orientation": dict(direction="inside_out back_to_front upside_down normal",
                                markers=names, reference=text, landmarks_matched=bool),
    "styling_motion": dict(samples=_samples, axis=text, unit=text, tracked=bool, continuous=bool,
                           pose_controlled=bool, camera_controlled=bool, maintained=bool,
                           comparable_cycles=bool, returned=bool),
    "styling_action": dict(actor=text, tracked=bool, continuous=bool,
                           action="tying untying wrapping turning lifting exchanging fastening "
                                  "unfastening removing pushing adjusting passive"),
    "styling_operation": dict(operation=" ".join(TESTS), reference=text, retained=text, change=text,
                              aligned=bool, observed=discriminators),
    "styling_capability": dict(configuration=text, entity_matched=bool,
                               statement="explicitly_allows explicitly_excludes general"),
}


def _family(c):
    core = c.get("defining", [])
    readings = c.get("landmarks", {})
    if not (core and c.get("variation") and c.get("aligned") and c.get("competitor")):
        return None
    states = {readings.get(point) for point in core}
    if "contradiction" in states:
        return False
    if states <= {"match", "within_variation"} and c.get("distinguished"):
        return "defining relationships aligned"
    return None


def _tuck(c, partial):
    extent = c.get("extent")
    if (extent == "all_outside" and c.get("enters") or
            extent == "all_inside" and c.get("exterior_edge") or
            extent == "mixed" and (c.get("enters") is False or c.get("exterior_edge") is False)):
        raise ValueError("Incompatible tuck extent and segment evidence")
    if not c.get("receiver_traced") or not c.get("continuous"):
        return None
    if c.get("enters"):
        if not partial:
            return "entry beneath receiving boundary"
        if c.get("exterior_edge"):
            return "entry and exterior on the same component"
        if extent == "all_inside":
            return False
    if c.get("exterior_edge") and extent == "all_outside":
        return False
    return None


def _fastening(c):
    if "positions" in c and ("joined_length" in c or "usable_length" in c):
        raise ValueError("Measure positions or path length separately")
    if "joined_length" in c and "usable_length" in c and c["joined_length"] > c["usable_length"]:
        raise ValueError("Joined length exceeds usable length")
    if not c.get("functional") or not c.get("mechanism"):
        return None
    if "positions" in c:
        states = set(c["positions"].values())
        complete = c.get("complete_route") and "hidden" not in states
        engaged = "engaged" in states
        partial = "disengaged" in states
    elif "joined_length" in c:
        complete = c.get("complete_route") and "usable_length" in c
        engaged = c["joined_length"] > 0
        partial = complete and c["joined_length"] < c["usable_length"]
    else:
        return None
    if engaged:
        if partial:
            return "partly engaged"
        return "fully engaged" if complete else "engaged, extent unresolved"
    return False if complete else None


def _extension(c, bag):
    if not (c.get("aligned") and c.get("endpoints_traced") and c.get("unit")
            and {"first", "second", "error"} <= c.keys()):
        return None
    # Error is the supplied bound on the signed difference, in the same unit.
    delta = number(c["first"] - c["second"])
    if delta > c["error"]:
        direction = "outward" if bag else "below"
        value = f"{delta} {c['unit']} {direction}"
        if "reference_span" in c:
            value += f" ({number(delta / c['reference_span'])} reference spans)"
        return value
    if delta <= -c["error"]:
        return False
    return None


def _motion(c):
    samples = c.get("samples", [])
    if not all(c.get(k) for k in ("axis", "unit", "tracked", "continuous", "pose_controlled",
                                  "camera_controlled")) or len(samples) < 2:
        return None
    # A pair of disjoint uncertainty intervals establishes a local change.
    # An overlapping interval does not establish constancy.
    bounds = []
    for sample in samples:
        delta = sample["first"] - sample["second"]
        bounds.append((number(delta - sample["error"]), number(delta + sample["error"])))
    moved = max(low for low, high in bounds) > min(high for low, high in bounds)
    if moved and c.get("maintained"):
        raise ValueError("Maintained separation contradicts resolved relative movement")
    if not moved:
        return False if c.get("maintained") else None
    if c.get("returned") and (len(samples) < 3 or bounds[-1][0] > bounds[0][1]
                              or bounds[0][0] > bounds[-1][1]):
        raise ValueError("A return requires supported starting, displaced and compatible final positions")
    if c.get("comparable_cycles"):
        # Require a resolved shift in the same direction at matching phases
        # in distinct cycles. Adjacent frames of one excursion cannot count.
        seen = {}
        for i, start in enumerate(samples):
            if "cycle" not in start:
                continue
            for j in range(i + 1, len(samples)):
                end = samples[j]
                if end.get("cycle") != start["cycle"] or end["phase"] == start["phase"]:
                    continue
                if bounds[j][0] > bounds[i][1]:
                    direction = "increasing"
                elif bounds[i][0] > bounds[j][1]:
                    direction = "decreasing"
                else:
                    continue
                key = start["phase"], end["phase"], direction
                if key in seen and seen[key] != start["cycle"]:
                    return "recurring relative movement"
                seen[key] = start["cycle"]
    if c.get("returned"):
        return "temporary displacement with return"
    return "relative displacement in observed interval"


def _compare(c, attribute):
    if not (c.get("resolved") and c.get("comparable") and c.get("first") and c.get("second")):
        return None
    same = c["first"].casefold() == c["second"].casefold()
    if attribute:
        if c.get("attribute") and c.get("scale"):
            return False if same else c["attribute"] + " contrast"
    elif c.get("depth"):
        return c["depth"] + " match" if same else False
    return None


def _test(feature, c):
    if feature == "layering":
        if c.get("projection_only") and c.get("order_cue"):
            raise ValueError("Projection alone cannot supply a physical order cue")
        if c.get("boundaries_traced") and c.get("order_cue") and "order" in c:
            return "first outside second" if c["order"] == "first_outside" else False
    elif feature == "interaction":
        if c.get("same_projection") and c.get("targets_matched"):
            return {"first_interrupts": "first obscures second", "second_interrupts": False,
                    "clear_gap": False, "adjacent": False}.get(c.get("edge"))
    elif feature == "family_membership":
        return _family(c)
    elif feature == "styling_strata":
        if c.get("two_surfaces") and c.get("cue") in ("edge", "overlap", "reveal", "projection"):
            return "apparent strata"
        if c.get("two_surfaces") is False and c.get("cue") == "continuous":
            return False
    elif feature == "styling_opening":
        if c.get("edges_traced") and "shape" in c:
            return False if c["shape"] == "uninterrupted" else c["shape"]
    elif feature == "styling_direct_skin":
        if c.get("covering") in ("textile", "openwork", "sheer") or c.get("substrate") in ("textile", "other"):
            return False
        if c.get("anatomical_continuity") and c.get("substrate") == "skin" and c.get("covering") == "uncovered":
            return "directly uncovered skin"
    elif feature == "styling_scrunching":
        if c.get("bend_controlled") and c.get("stacked_folds") and c.get("axial_compression"):
            return "scrunched"
        if c.get("stacked_folds") is False and c.get("axial_compression") is False:
            return False
    elif feature == "styling_cuff_turn":
        if c.get("continuous"):
            if c.get("edge") == "return":
                return "rolled" if c.get("successive_turns") else "turned edge"
            if c.get("edge") == "straight":
                return False
    elif feature == "styling_tuck_like":
        if c.get("disappears") and c.get("passes_clear"):
            raise ValueError("Trace a single segment at this boundary")
        if c.get("receiver_traced"):
            if c.get("convergence") and c.get("disappears"):
                return "convergence at receiving boundary"
            if c.get("convergence") is False and c.get("passes_clear"):
                return False
    elif feature in ("styling_tuck", "styling_partial_tuck"):
        return _tuck(c, feature == "styling_partial_tuck")
    elif feature == "styling_asymmetry":
        if all(c.get(k) for k in ("left", "right", "attribute", "sides_matched", "pose_controlled",
                                  "both_resolved")):
            return "unequal " + c["attribute"] if c["left"].casefold() != c["right"].casefold() else False
    elif feature == "styling_edges":
        if c.get("both_traced"):
            return c.get("arrangement")
    elif feature == "styling_fastening":
        return _fastening(c)
    elif feature in ("styling_extension", "styling_bag_projection"):
        return _extension(c, feature == "styling_bag_projection")
    elif feature == "styling_framing":
        if c.get("center_traced") and c.get("boundaries_matched"):
            return {"between": "framed center", "outside": False}.get(c.get("position"))
    elif feature in ("styling_color_match", "styling_contrast"):
        return _compare(c, feature == "styling_contrast")
    elif feature == "styling_contact":
        if c.get("depth_resolved"):
            return {"touch": "contact", "gap": False}.get(c.get("interface"))
    elif feature in ("styling_wrapped", "styling_tied", "styling_threaded"):
        if c.get("path_traced"):
            path = c.get("path")
            if path in ("around", "knot", "interlaced", "entry_and_exit"):
                return path
            if path in ("clear", "unknotted", "bypass"):
                return False
    elif feature == "styling_role":
        if all(c.get(k) for k in ("reference", "conventional_role", "observed_role", "identity",
                                  "continuous", "use_cue")):
            if c["conventional_role"].casefold() != c["observed_role"].casefold():
                return c["observed_role"]
            if c.get("exclusive_use"):
                return False
    elif feature == "styling_orientation":
        if c.get("reference") and c.get("markers") and c.get("landmarks_matched"):
            return False if c.get("direction") == "normal" else c.get("direction")
    elif feature == "styling_motion":
        return _motion(c)
    elif feature == "styling_action":
        if c.get("continuous") and c.get("tracked"):
            if c.get("action") == "passive":
                return False
            if c.get("actor"):
                return c.get("action")
    elif feature == "styling_operation":
        return operation(c)
    elif feature == "styling_capability":
        if c.get("entity_matched") and c.get("configuration"):
            return {"explicitly_allows": c["configuration"],
                    "explicitly_excludes": False}.get(c.get("statement"))
    return None


def assess(feature_id, cues):
    """Return draft kwargs only, leaving participant, state, evidence and pins to the caller.

    visibility refers to the scoped diagnostic, not to the entire source.
    coverage is a description of a completed inspection, never a negative
    by itself. Supply canonical categories for attributes and role names.
    Disputed eligibility is retained independently of the feature reading.
    """
    text(feature_id)
    if feature_id not in FEATURES:
        raise ValueError("Unknown styling feature")
    schema = _SCHEMAS[feature_id]
    fields(cues, (), schema.keys() | _CONTROLS.keys() | {"basis"})
    if "basis" in cues:
        if cues["basis"] not in FEATURES[feature_id]["bases"]:
            raise ValueError("Unsupported basis for this styling question")
        cues = {k: v for k, v in cues.items() if k != "basis"}
    for key, value in cues.items():
        check(value, schema.get(key, _CONTROLS.get(key)))
    rule = FEATURES[feature_id]
    eligibility = cues.get("eligibility", "eligible")
    if eligibility != "eligible" and "eligibility_reason" not in cues:
        raise ValueError("Supply the basis for exclusion or disputed eligibility")
    if eligibility == "ineligible":
        if cues.keys() - {"eligibility", "eligibility_reason"}:
            raise ValueError("Separate exclusion from inspection")
        return dict(status="not_applicable", reason=cues["eligibility_reason"])
    visibility = cues.get("visibility")
    if not cues:
        visibility = "unexamined"
    if visibility is None:
        raise ValueError("Supply visibility for the diagnostic cue")
    if visibility == "conflicting":
        if not cues.get("alignment_checked") or len(cues.get("readings", [])) < 2:
            raise ValueError("Check alignment and retain competing readings")
    elif "alignment_checked" in cues or "readings" in cues:
        raise ValueError("Resolve or flag the conflict before assessment")
    notes = {}
    if eligibility == "disputed":
        notes["uncertainty"] = "Eligibility disputed. " + cues["eligibility_reason"]
    if visibility == "unexamined":
        if cues.keys() & schema.keys() or "coverage" in cues:
            raise ValueError("An unexamined opportunity cannot carry inspection cues")
        return dict(status="not_examined", reason="Inspection incomplete.", **notes)
    if visibility == "conflicting":
        return dict(status="conflicting", reason="Aligned evidence disagrees.",
                    alternatives=list(cues["readings"]), **notes)
    if visibility not in ("clear", "partial") or not (cues.keys() & schema.keys()):
        return dict(status="not_observable",
                    reason=cues.get("limitation", "Missing diagnostic evidence. Visibility " + visibility),
                    missing=rule["required_evidence"], **notes)
    result = _test(feature_id, cues)
    # Retain the raw localized inputs even for a withheld classification.
    record = " Supplied cues " + dump(cues)
    if visibility == "clear":
        if result is False and "coverage" in cues:
            return dict(status="absent", reason="Contrary evidence in the inspected scope." + record,
                        negative_coverage=cues["coverage"], **notes)
        if isinstance(result, str):
            return dict(status="present", reason=rule["preferred"] + "." + record,
                        value=result, **notes)
    missing = rule["negative_evidence"] if result is False else rule["required_evidence"]
    if feature_id == "styling_operation" and "operation" in cues:
        required = [x for x in TESTS[cues["operation"]] if x not in cues.get("observed", [])]
        if required:
            missing += " Check " + ", ".join(required) + "."
    alternatives = list(rule["alternatives"])
    if feature_id == "family_membership" and "competitor" in cues and cues["competitor"] not in alternatives:
        alternatives.append(cues["competitor"])
    return dict(status="indeterminate", reason=rule["fallback"] + record, alternatives=alternatives,
                missing=missing, **notes)


def question(feature_id):
    """Return a JSON guide to a question and its accepted cue vocabulary."""
    text(feature_id)
    if feature_id not in FEATURES:
        raise ValueError("Unknown styling feature")
    types = {bool: "boolean", text: "text", _classification: "resolved class", number: "finite number",
             positive: "positive number",
             nonnegative: "nonnegative number", names: "distinct names",
             discriminators: "list of observed tests for the proposed operation",
             _positions: {"position ID": ["engaged", "disengaged", "hidden"]},
             _landmarks: {"landmark": ["match", "within_variation", "contradiction", "hidden",
                                       "uncertain", "common"]},
             _samples: [dict(ms="increasing timestamp", first="position", second="position",
                             error="bound on the difference", cycle="optional ID", phase="optional name")]}
    specs = _CONTROLS | _SCHEMAS[feature_id]
    result = dict(definition=deepcopy(FEATURES[feature_id]),
                  fields={k: v.split() if isinstance(v, str) else types[v] for k, v in specs.items()},
                  instructions="Use {} for unexamined. Supply diagnostic visibility. Omit unknown fields. "
                  "Absence also needs a description of complete inspection in coverage. "
                  "Use canonical terms at one classification depth when comparing labels.")
    if feature_id == "styling_operation":
        result["tests"] = {k: list(v) for k, v in TESTS.items()}
    if feature_id in ("styling_extension", "styling_bag_projection", "styling_motion"):
        result["measurement"] = (
            "Use a single scale. Subtract the second participant's coordinate from the first. "
            "Supply the error bound on that difference in the same unit. "
            "For extension use a downward axis and for bag projection use an outward axis.")
    result["fields"]["basis"] = list(FEATURES[feature_id]["bases"])
    return result
