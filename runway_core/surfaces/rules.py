"""Scoped Edition 5 questions for draft recording, with no recognition or acceptance step.

For visual questions each term in TESTS is a supplied boolean observation at
the exact question scope. Missing and false cues never establish absence.
Use a separate qualifier per proposition when recording several readings.
A claim requires a human mapping of the statement to a term and dimension.
Phase 3 checks actual evidence pins, visibility, side, state and participant.
"""

import re

from ..observations.definitions import DEFINITIONS
from ._common import flag, obj, require, text


# preferred label, decisions, jointly necessary cues, closest alternative.
# Textual descriptions are also exposed in the Phase 3 recording definitions.
TESTS = {
    "application": ("Localized material application", [79, 80, 93, 94],
                    "located_region traced_transition", "Fold on a continuous substrate"),
    "looped_yarn": ("Looped yarn appearance", [82],
                    "continuous_yarn protruding_loop", "Printed mark or crossing"),
    "interlacement": ("Visible textile interlacement", [83],
                      "resolved_elements alternating_crossings", "Printed grid"),
    "twill": ("Twill structure", [83], "interlaced_yarns offset_binding_points structural_diagonal",
              "Diagonal graphic"),
    "satin_weave": ("Satin structure", [83, 85], "distributed_bindings elongated_floats face_predominance",
                   "Satin-like gloss without resolved weave"),
    "rib_knit": ("Rib knitting", [83], "resolved_loops alternating_face_reverse_columns",
                 "Ribbed surface without diagnostic loops"),
    "laminate": ("Joined preformed layers", [84, 90],
                 "distinct_preformed_layers joined_interface", "Glossy coating or loose overlay"),
    "satin_like": ("Satin-like luster", [85], "smooth_face directional_luster", "Pale matte cloth"),
    "leather_like": ("Leather-like appearance", [86, 91],
                     "skin_like_grain panel_surface", "Brushed or embossed textile"),
    "gloss": ("Localized gloss", [87, 105], "sharp_highlight shifts_with_geometry",
              "Fixed pale decoration"),
    "metallic": ("Metallic-looking reflection", [86, 87, 105],
                 "metal_like_reflection contrast_structure", "Silver or yellow color alone"),
    "iridescence": ("Iridescent appearance", [87, 105],
                    "tracked_patch repeated_hue_shift angle_change comparable_light stable_processing",
                    "Changing illumination or moving white glint"),
    "openwork": ("Physical openings", [84, 88, 94],
                 "traced_apertures resolved_edges", "Depicted grid or transparent covering"),
    "transmission": ("Apparent transparency", [88, 105],
                     "continuous_cover underlying_detail_traced", "Uncovered aperture"),
    "translucency": ("Apparent translucency", [88, 105],
                     "continuous_cover softened_underlying_form", "Thin-looking opaque surface"),
    "flutter": ("Observed free-edge flutter", [89],
                "tracked_free_edge continuous_shot repeated_oscillation stable_reference",
                "Camera movement or one displacement"),
    "recovery": ("Observed recovery after release", [89],
                 "tracked_shape observed_load release return comparable_view",
                 "Change in support or perspective"),
    "contrast": ("Visible material contrast", [92, 93],
                 "both_applications same_state same_dimension different_responses comparable_light",
                 "Variation in illumination across one material"),
    "color_field": ("Spatially anchored color field", [97, 98, 102, 104, 113, 114],
                    "localized_color anchored_boundary lighting_checked", "Moving highlight or shadow"),
    "color_sample": ("Comparable regional image sample", [97, 99, 100, 101, 113, 114],
                     "recorded_coordinates known_profile adequate_resolution controlled_light unclipped_interior",
                     "Clipped highlight or mixed boundary"),
    "accent": ("Candidate color accent", [103, 109, 110],
               "localized_color neighborhood_contrast placement_context",
               "Small low-contrast detail"),
    "color_block": ("Color block", [108], "coherent_field compositional_division",
                    "Cast shadow or fold"),
    "reveal": ("Color revealed during movement", [106],
               "same_region continuous_shot previously_hidden newly_visible",
               "Exposure change on a visible patch"),
    "family_echo": ("Repeated named color family", [98, 107, 111, 112],
                    "both_regions same_depth same_family same_state",
                    "Two unresolved shade names"),
    "motif": ("Recognizable motif", [115, 116, 129, 130, 132],
              "identifiable_mark localized_on_surface", "Texture or structural grid alone"),
    "ground": ("Pattern ground", [103, 115, 120],
               "defined_field resolved_figure_ground supporting_background",
               "Symmetric field or unresolved open space"),
    "structural_pattern": ("Organized structural pattern", [84, 115, 129],
                           "traced_structure organized_geometry", "Unorganized texture"),
    "floral": ("Floral subject", [116, 117], "petal_group recognizable_flower",
               "Compact spot at low resolution"),
    "houndstooth": ("Houndstooth-like check", [116], "broken_check projecting_teeth",
                    "Unresolved angular check"),
    "rendering": ("Shaded rendering", [117], "defined_contour internal_tonal_modeling",
                  "Shadow on projecting ornament"),
    "repeat": ("Two-dimensional projected repeat", [118, 119],
               "homologous_landmarks independent_translations withheld_matches combined_return alternatives_checked",
               "A single row or local recurrence"),
    "placement": ("Border placement", [118, 121],
                  "traced_edge design_follows_edge", "Coincidental alignment at one point"),
    "embroidery": ("Stitched decoration", [90, 122], "traceable_stitches thread_paths form_design",
                   "Raised or depicted outline"),
    "ornament": ("Projecting ornament", [123],
                 "distinct_body support_located profile_projection", "Flat depiction with shading"),
    "fraying": ("Frayed-looking edge", [124],
                "disrupted_edge exposed_loose_ends", "Printed wear or regular fringe"),
    "artwork": ("Visually corresponding artwork", [125, 129, 131, 132],
                "distinctive_contours internal_details group_geometry supported_transform withheld_matches compatible_details",
                "Shared subject without corresponding drawing"),
    "continuation": ("Motif continuing across a boundary", [126],
                     "corresponding_landmarks phase_aligned trace_across_boundary",
                     "Separate coordinated applications"),
    "simulation": ("Depicted construction detail", [91, 127],
                   "recognizable_referent depicted_on_surface", "Physical feature alone"),
    "motif_motion": ("Motif movement relative to its support", [128],
                     "tracked_motif tracked_support continuous_shot relative_displacement comparable_view",
                     "Camera motion or concealment in a fold"),
}

CLAIMS = {
    "component_material": ("Reported component material", [79, 80, 95, 96],
                           ("fiber", "substance", "fabric", "coating", "element", "architecture")),
    "surfaces_process": ("Attributed surface operation", [90, 122, 124], ("operation",)),
    "surfaces_color_name": ("Attributed color name", [97, 98], ("color",)),
    "surfaces_specimen": ("Reported specimen test", [81, 89, 95, 96, 97, 105],
                          ("composition", "mechanical", "instrumental_color")),
    "surfaces_intent": ("Attributed design intention", [91, 124, 127], ("intent",)),
}


def _definition(key, label, decisions, cues, alternative, claim=False):
    pair = key in ("contrast", "family_echo", "continuation")
    unit = ("Component and cited proposition" if claim else
            "Pair of localized participants in one state" if pair else
            "Scoped visible application, region or tracked action")
    return dict(
        preferred=label, parent=("Component attribution" if claim else
                                 "Surface design" if decisions[0] >= 115 else
                                 "Color appearance" if decisions[0] >= 97 else "Material appearance and structure"),
        question=f"Is there evidence for {label.lower()} at this scope?",
        decisions=["D38", "D44"] + [f"D{x}" for x in decisions],
        aliases=[], variants=list(cues) if claim else [], unit=unit,
        entities=["component"] if claim else ["relationship"] if pair else ["region", "component", "layer"],
        bases=["claim" if claim else "visual"],
        required_evidence=("Match the exact item, component, statement and dimension."
                           + (" Retain a matched specimen, method, result and conditions."
                              if key == "specimen" else "") if claim else
                           "Establish all of " + ", ".join(c.replace("_", " ") for c in cues) + "."),
        negative_evidence=("Explicit same-scope exclusion or exhaustive incompatible declaration."
                           if claim else "Resolve and inspect the whole relevant scope and document contrary evidence."),
        supporting=["Matched source record" if claim else "Matched detail or continuous footage"],
        alternatives=[alternative], exclusions=[alternative, "Missing evidence"],
        combinations=["Independent readings on the same application"],
        fallback=f"Keep the evidence and leave {label.lower()} unresolved.",
        denominator=f"{unit} population including unresolved units. Reconcile repeated views.",
        validation=f"Audit {label.lower()}, missed units and confusion with {alternative.lower()} independently.")


FEATURES = {"component_material": DEFINITIONS["component_material"]}
for _key, (_label, _ds, _cues, _alt) in TESTS.items():
    FEATURES["surfaces_" + _key] = _definition(_key, _label, _ds, _cues.split(), _alt)
for _id, (_label, _ds, _terms) in CLAIMS.items():
    if _id != "component_material":
        FEATURES[_id] = _definition(_id[9:], _label, _ds, _terms, "Different component or version", True)


def _open(reason):
    return dict(status="not_observable", missing=reason, reason="Evidence unavailable at this scope.")


def _claim(feature, c):
    """Scope and literal-term guard on mappings, not a natural language parser.

    The mapper supplies assertion polarity and dimension. A mention alone
    cannot establish composition. Preserve ambiguous, translated and
    qualified wording for manual review when no direct term matches.
    """
    fields = {"target", "reported", "dimension", "component_id", "source_component_id",
              "scope", "item_matched", "assertion", "statement"}
    test = feature == "surfaces_specimen"
    if test:
        fields.update(["specimen_id", "method", "conditions", "result", "specimen_matched"])
    obj(c, optional=fields)
    bools = {"item_matched", "specimen_matched"}
    flag(*(c[k] for k in c.keys() & bools))
    text(*(c[k] for k in c.keys() - bools))
    if "dimension" in c:
        require(c["dimension"] in CLAIMS[feature][2], "Unsupported claim dimension")
    if "scope" in c:
        require(c["scope"] in ("entity", "appearance", "collection"), "Invalid source scope")
    if "assertion" in c:
        require(c["assertion"] in ("states", "excludes", "exhaustive_exclusion", "mentions"),
                "Use a specific source assertion")
    if (c.keys() != fields or c["scope"] != "entity" or not c["item_matched"]
            or c["component_id"] != c["source_component_id"] or (test and not c["specimen_matched"])):
        return _open("Need an explicit statement matched to this exact item, component and evidence type.")
    named = re.search(r"(?<!\w)" + re.escape(c["reported"]) + r"(?!\w)", c["statement"], re.I)
    qualified = named and (
        re.search(r"\b(no|not|without|imitation|faux|simulated)\s+$", c["statement"][:named.start()], re.I)
        or re.match(r"[- ](?:like|effect|look|free)\b", c["statement"][named.end():], re.I))
    if (c["reported"] != c["target"] or c["assertion"] == "mentions"
            or (qualified and c["assertion"] == "states")
            or (not named and c["assertion"] != "exhaustive_exclusion")):
        return dict(status="indeterminate", reason="The wording does not settle the requested proposition.",
                    alternatives=FEATURES[feature]["alternatives"][:], missing="Direct identification or exclusion")
    if c["assertion"] != "states":
        return dict(status="absent", negative_coverage=c["statement"],
                    reason="Explicit or exhaustive exclusion at the matched component and dimension.")
    reason = f"Source identifies {c['dimension']} on {c['component_id']}."
    if test:
        reason += f" Specimen {c['specimen_id']}, {c['method']}, {c['conditions']}, {c['result']}."
    return dict(status="present", value=c["reported"], reason=reason,
                uncertainty="Attributed to the cited source. Independent verification is separate.")


def assess(feature_id, cues):
    """Return only Phase 3 reading fields. Inspection states are mutually exclusive.

    A single unexamined, inapplicable, unavailable or conflict field describes
    that circumstance in words. Conflicts require distinct evidence in record().
    For a visual negative supply both inspected_scope and contrary_evidence.
    """
    text(feature_id)
    require(feature_id in FEATURES and isinstance(cues, dict), "Unknown feature or malformed cues")
    for field, status in (("unexamined", "not_examined"), ("inapplicable", "not_applicable"),
                          ("unavailable", "not_observable"), ("conflict", "conflicting")):
        if field in cues:
            obj(cues, [field])
            text(cues[field])
            return _open(cues[field]) if field == "unavailable" else dict(status=status, reason=cues[field])
    if feature_id in CLAIMS:
        return _claim(feature_id, cues)
    spec = FEATURES[feature_id]
    required = TESTS[feature_id[9:]][2].split()
    obj(cues, optional=required + ["inspected_scope", "contrary_evidence", "limitation"])
    flag(*(cues[k] for k in cues.keys() & set(required)))
    text(*(cues[k] for k in cues.keys() - set(required)))
    missing = [k.replace("_", " ") for k in required if not cues.get(k)]
    if "contrary_evidence" in cues:
        require(missing, "Incompatible cues require separate evidence and conflict review")
        if "inspected_scope" in cues and "limitation" not in cues:
            return dict(status="absent", reason=cues["contrary_evidence"],
                        negative_coverage=cues["inspected_scope"])
    if not missing and "limitation" not in cues:
        return dict(status="present", value=spec["preferred"],
                    reason="Supplied cues include " + ", ".join(k.replace("_", " ") for k in required) + ".")
    need = ", ".join(missing + ([cues["limitation"]] if "limitation" in cues else []))
    if not (any(cues.get(k) for k in required) or "contrary_evidence" in cues):
        return _open(need)
    return dict(status="indeterminate", alternatives=spec["alternatives"][:],
                reason=spec["fallback"], missing=need)


def examples():
    """Small visual examples for the shared draft recorder, on a localized region."""
    return [dict(feature_id="surfaces_gloss", cues=dict(sharp_highlight=True, shifts_with_geometry=True),
                 expected_status="present"),
            dict(feature_id="surfaces_gloss", cues=dict(sharp_highlight=True),
                 expected_status="indeterminate")]
