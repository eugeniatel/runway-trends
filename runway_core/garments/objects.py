"""Object boundaries, continuity, attribution and within-object operations."""

from .core import Check, absent, apply, definition, present, uncertain


def divided(rule, data, basis):
    opening = data.get("opening")
    if opening == "two" and data.get("separate_hems") and data.get("inner_paths"):
        return present("Separate leg openings", "Both inner paths and separate hems are traceable.")
    if opening == "one" and data.get("perimeter_traced") and data.get("hidden_layer_excluded"):
        if not (data.get("separate_hems") or data.get("inner_paths")):
            return absent("One opening traced around the entire body. A hidden divided layer was excluded.",
                          "The examined section is undivided.")
    return uncertain(rule)


def continuity(rule, data, basis):
    if data.get("waist") in ("continuous", "permanent_join") and data.get("both_sections_traced"):
        return present("Connected", "The structure continues across the waist.")
    if data.get("waist") == "separate" and data.get("both_sections_traced") and data.get("junction_checked"):
        return absent("Both edges traced across the entire waist junction.",
                      "Independent structures remain separate through the waist.")
    return uncertain(rule)


def garment_structure(waist_cues, lower_cues):
    """D11 candidate structures for the same scoped sections, never item counts.

    Preserve both original D38 answers. A continuous hem and a connected
    waist answer separate questions, including on layered ensembles.
    """
    waist = apply(CHECKS["garments_waist_continuity"], waist_cues)
    lower = apply(CHECKS["garments_leg_division"], lower_cues)
    possibilities = {
        ("present", "absent"): "continuous undivided garment",
        ("present", "present"): "divided one-piece garment",
        ("absent", "absent"): "separate upper and undivided lower section",
        ("absent", "present"): "separate upper and divided lower section",
    }
    candidates = []
    if "not_applicable" not in (waist["status"], lower["status"]):
        for (connection, division), candidate in possibilities.items():
            if waist["status"] in ("present", "absent") and waist["status"] != connection:
                continue
            if lower["status"] in ("present", "absent") and lower["status"] != division:
                continue
            candidates.append(candidate)
    return dict(waist=waist, lower=lower, candidates=candidates)


def independent(rule, data, basis):
    if data.get("junction") in ("fixed", "continuous") and data.get("entire_boundary"):
        if data.get("independent_use"):
            raise ValueError("Reconcile fixed integration and independent use on this candidate")
        return absent("Fixed integration verified along the complete candidate boundary.",
                      "Retain this element as a component of its parent.")
    if (data.get("independent_use") or
            (data.get("junction") == "separate" and data.get("own_structure") and data.get("entire_boundary"))):
        if data.get("junction") in ("fixed", "continuous"):
            return uncertain(rule)
        if data.get("kind") == "container" and not (data.get("separate_mouth") and data.get("usable_body")):
            return uncertain(rule, "Establish a separate mouth and usable container body.")
        if data.get("kind"):
            return present("Independent " + data["kind"], "A separate usable object is established.")
    return uncertain(rule)


def attribution(rule, data, basis):
    if data.get("source_scope") == "entity" and data.get("exact_match") and data.get("statement"):
        if data.get("subject"):
            return present(data["statement"], "Matched item-specific source for " + data["subject"] + ".")
    return uncertain(rule)


# These are tests of a named operation, not a claim about intention or
# manufacturing history. Physical origins and material identity use the
# claim path. Cross-item styling and movement belong to the styling domain.
OPERATIONS = {
    "hybridization": "distinct_contributing_forms one_finished_form",
    "integration": "contributing_structures permanent_join",
    "false layering": "apparent_layers insert_termination separate_layer_excluded",
    "trompe-l'oeil": "depicted_detail surface_continuity simulation_traced",
    "deconstruction": "internal_structure exposed_construction",
    "reconstruction": "preexisting_structures origin_traced reassembly_joins",
    "displacement": "relocated_component structural_fixing styling_excluded",
    "inversion": "interior_outward built_in_reversal styling_excluded",
    "fragmentation": "isolated_section continuation_excluded",
    "exaggeration": "comparable_scale enlargement",
    "reduction": "entire_region_checked comparison_supported reduction_visible",
    "conversion": "working_connection alternate_configuration",
    "modularity": "units_identified interchange_demonstrated",
    "repetition": "duplicate_components one_owner layering_excluded",
    "structural contradiction": "expected_behavior sustained_contrary_behavior matched_views",
    "modular assembly": "recognizable_units connector_traced reconfiguration_demonstrated",
    "structural softening": "retained_case_hardware collapsing_walls grip_only_excluded",
    "concealed construction": "internal_structure design_concealment revealing_angle",
    "category fusion": "dual_roles same_component functional_connection",
    "scale transformation": "reference_scale comparable_scale changed_scale",
    "functional concealment": "hidden_function operation_demonstrated",
    "object reconstruction": "recognizable_source_objects origin_traced reassembly_joins",
}
CLAIM_OPERATIONS = {
    "material imitation": "actual_material visual_reference",
    "material substitution": "actual_material reference_material",
    "reconstruction": "source_garment reassembly",
    "object reconstruction": "source_object reassembly",
    "functional concealment": "concealed_mechanism documented_function",
    "conversion": "alternate_configuration documented_capability",
    "structural softening": "original_structure construction_change",
}
OP_CUES = sorted({cue for combo in OPERATIONS.values() for cue in combo.split()}
                 | {"zip", "patchwork", "fold", "adjacent_forms", "hidden_edge", "styling_change"})
CLAIM_CUES = sorted({cue for combo in CLAIM_OPERATIONS.values() for cue in combo.split()})
REFERENCE = dict(reference=str, component=str, location=str, retained=str, change=str, result=str)


def operation(rule, data, basis):
    kind = data.get("operation")
    if not kind:
        raise ValueError("Specify the proposed operation")
    if basis == "claim":
        if not (data.get("source_scope") == "entity" and data.get("exact_match")):
            return uncertain(rule, "A source matching the specific object and operation.")
        tests = CLAIM_OPERATIONS
    else:
        tests = OPERATIONS
    missing = [key for key in REFERENCE if key not in data]
    missing.extend(cue for cue in tests[kind].split() if cue not in data.get("observed", []))
    if missing:
        return uncertain(rule, "Check " + ", ".join(missing).replace("_", " ") + ".")
    reason = (f"Relative to {data['reference']}, {data['retained']} persists. "
              f"At {data['location']} the {data['component']} shows {data['change']}. "
              f"Result described as {data['result']}.")
    if basis == "claim":
        reason = "Item-specific attribution. " + reason
    return present(kind, reason)


BOUNDARY = dict(kind=("garment", "accessory", "container", "prop"),
                junction=("fixed", "continuous", "releasable", "separate", "hidden"),
                entire_boundary=bool, own_structure=bool, independent_use=bool, separate_mouth=bool,
                usable_body=bool, moves_separately=bool, shared_grip=bool)
MATCH = dict(source_scope=("collection", "line", "appearance", "entity"), exact_match=bool)
CHECKS = {
    "garments_leg_division": Check(
        definition("Leg division", "Lower structure", "Does this layer have two leg openings?",
                   "D09 D11 D17", "One lower section",
                   "Trace inner leg paths and separate hems through a stride.",
                   ["Central fold", "Slit", "Concealed division"], "Keep the skirt-like or divided outline.",
                   negative="Trace one opening around the body and exclude hidden division."),
        dict(opening=("one", "two", "hidden"), separate_hems=bool, inner_paths=bool,
             perimeter_traced=bool, hidden_layer_excluded=bool, center_fold=bool), divided),
    "garments_waist_continuity": Check(
        definition("Torso continuity", "One-piece construction", "Are the sections joined at the waist?",
                   "D11 D12 D14 D17", "One torso to lower-body interface",
                   "Trace both sections and the join through the waist.",
                   ["Separate matching pieces", "Belt concealing join"], "Keep both visible sections.",
                   negative="Trace separate structures across the entire junction."),
        dict(waist=("continuous", "permanent_join", "separate", "hidden"),
             both_sections_traced=bool, junction_checked=bool, shared_pattern=bool), continuity),
    "garments_independence": Check(
        definition("Physical independence", "Object boundary", "Is this candidate a separate usable object?",
                   "D05 D06 D12 D14 D15 D17 D18 D26 D29 D31", "One candidate object",
                   "Trace a complete independent structure or verify separate use. Check mouths on containers.",
                   ["Integrated panel", "Detachable part", "Separate item"],
                   "Keep visible forms and leave the exact item count unresolved.",
                   negative="Establish permanent integration into a parent across the candidate boundary.",
                   exclusions=["Free movement alone", "Removability alone", "Shared grip"],
                   combinations=["Currently attached", "One of several coordinated pieces"],
                   denominator="Candidate units only. Compare alternative physical populations separately."),
        BOUNDARY, independent),
    "garments_attribution": Check(
        definition("Reported object information", "Documentation",
                   "What does the source identify for this object?",
                   "D01 D02 D03 D11 D12 D13 D15 D19 D21 D23 D25 D27 D28 D29 D31",
                   "One specified item-level source claim",
                   "Match the exact entity and retain the source wording at its scope.",
                   ["Related variant", "Collection-wide description"], "Keep the broader source claim separately.",
                   bases=("claim",)),
        dict(MATCH, subject=("house name", "model", "commercial size", "source garment", "function",
                             "set membership", "construction", "capability", "mechanism"),
             statement=str), attribution),
}

for name, basis, operations, options in (
        ("transformation", "visual", OPERATIONS, OP_CUES),
        ("reported_transformation", "claim", CLAIM_OPERATIONS, CLAIM_CUES)):
    fields = dict(REFERENCE, operation=tuple(operations), observed=options)
    if basis == "claim":
        fields.update(MATCH)
    CHECKS["garments_" + name] = Check(
        definition("Object transformation" if basis == "visual" else "Attributed transformation",
                   "Design operation", "Which change relative to the specified reference is supported?",
                   "D05 D08 D15 D16 D30 D32 D172", "One object, operation, component and reference",
                   "Identify the reference, component, location, surviving features, change and result.",
                   ["Styling alone", "Unresolved process", "Concealment"],
                   "Keep the reference and observed difference. Withhold the disputed operation.",
                   variants=operations, bases=(basis,), combinations=["Other operations on one object"],
                   supporting=[k + " requires " + v.replace("_", " ") for k, v in operations.items()],
                   exclusions=["Unusual silhouette alone", "Unknown origins"]),
        fields, operation)
