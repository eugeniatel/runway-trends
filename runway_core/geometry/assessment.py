"""D37–D38 evidence gate for one question at a time, before Phase 3 review.

Each sign is a supplied observation at the *same* target, view/state and
location, never a pixel detector. Pass a list of signs, e.g. from criteria(),
and visibility of the discriminator. Signs in a row are jointly necessary.
Independent rows can coexist. A negative needs its own exclusion test and
free-text coverage. Use separate observations for a different question,
state, owner, side, or for source attribution. The caller pins those fields
and the inspected evidence in observations.record. No values are accepted.
"""

from ..observations.definitions import DEFINITIONS
from ..observations.storage import text

FEATURES = {"attachment": DEFINITIONS["attachment"]}
_TESTS = {}
_VISIBILITY = {
    "clear", "partial", "conflicting", "occluded", "out_of_frame",
    "insufficient_resolution", "motion_obscured", "lighting_obscured",
    "unavailable", "unexamined",
}
_PARTS = "physical_item visible_form layer component region"
_SCALES = _PARTS + " appearance subject"


def _register(name, tests, weak, exclusion=""):
    _TESTS[name] = ([(value, signs.split()) for value, signs in tests.items()],
                    weak.split(), exclusion.split())


_register("attachment", {
    "continuous material": "junction_traced material_continuous",
    "physical join": "junction_traced joined_edges",
    "engaged connector": "junction_traced mating_parts engaged",
}, "overlap shared_motion free_end stitch_like_line contact connector",
          "junction_traced whole_junction separated")


def _rule(name, decisions, preferred, question, tests, weak, alternative,
          seek, *, entities=_PARTS, unit="one component or localized form",
          exclude="", basis="visual", compatible="Other independently established details"):
    key = "geometry_" + name
    _register(key, tests, weak, exclude)
    clauses, weak_signs, negative = _TESTS[key]
    chapter = 78 if max(decisions) >= 69 else 62
    requirements = " or ".join(" + ".join(row) for _, row in clauses).replace("_", " ")
    FEATURES[key] = dict(
        preferred=preferred,
        parent="Construction and design details" if chapter == 78 else "Silhouette and proportions",
        question=question, decisions=[f"D{d:02}" for d in sorted({37, 38, 44, *decisions, chapter})],
        aliases=[], variants=list(tests), entities=entities.split(), bases=[basis],
        required_evidence="At this scope establish " + requirements + ".",
        supporting=list(dict.fromkeys(s.replace("_", " ") for _, row in clauses for s in row)),
        negative_evidence=("Inspect the entire scoped target and establish " +
                           " + ".join(negative).replace("_", " ") + "." if negative else
                           "Withhold a negative in this protocol. Missing signs cannot exclude the feature."),
        exclusions=[s.replace("_", " ") + " alone" for s in weak_signs],
        alternatives=alternative.split(" / "), combinations=[compatible],
        fallback="Retain visible cues separately. Seek " + seek + ".",
        unit=unit + " at the specified region, side and state",
        denominator="All eligible instances of " + unit + ", retaining unresolved cases and counting repeated views once.",
        validation="Independently check ownership, omitted targets and " + seek +
                   " against " + alternative.lower() + ". Audit false positives and abstentions.",
    )


# D47–D49. Keep each target and its boundary contributors separate.
_rule("silhouette", [47, 49, 58, 61], "Visible outline",
      "Which outer contour can be followed at this scale?", {
          "styled look": "styled_look all_contributors both_edges",
          "clothing ensemble": "clothing external_objects_excluded garment_edges",
          "garment or visible form": "form own_edges",
          "component": "component own_edges",
          "regional section": "section layers_located both_edges",
      }, "bag_edge internal_line hidden_edge", "Combined outline / Intervening object",
      "both boundaries with their contributors", entities=_SCALES, unit="one named silhouette scale")
_rule("emphasis", [48, 56], "Visual emphasis", "What visibly marks this region?", {
    "internal line": "context internal_path",
    "color division": "context color_break",
    "surface change": "context texture_break",
    "motif placement": "context motif_contrast",
    "reflection": "context light_band",
}, "apparent_narrowing", "Exterior contour / Perceived emphasis",
      "the regional context around the marker", entities=_SCALES,
      compatible="Independent geometric narrowing")
_rule("shape", [47, 49, 56, 58], "Projected shape",
      "Which compatible shapes do the traced sides support?", {
          "linear": "sides_traced similar_separation",
          "boxy": "sides_traced similar_separation broad_to_length squared_transition",
          "A-line": "sides_traced widens_downward",
          "trapeze": "sides_traced widens_downward high_release little_waist_definition",
          "upper dominance": "sides_traced tapers_downward",
          "waist definition": "sides_traced waist_convergence renewed_expansion",
          "fit and flare": "sides_traced fitted_upper lower_release",
          "rounded": "sides_traced outward_curve inward_return",
          "balloon": "sides_traced fullness_above restricted_edge",
          "bubble": "sides_traced fullness_above rounded_turn_under",
          "late flare": "sides_traced close_upper close_lower late_release",
          "body following": "sides_traced reference_visible multiple_regions_followed",
          "asymmetric": "sides_traced differing_sides stance_checked",
      }, "wide_hem bow shadow front_only", "Pose / Obscured release / Different layer",
      "the change of direction and its owner", entities=_SCALES)
_rule("fit", [50, 51], "Apparent regional fit", "How does the surface follow its visible reference?", {
    "close conforming": "reference_visible small_changes_followed little_departure",
    "fitted": "reference_visible major_contours_followed",
    "skimming": "reference_visible broad_contour_followed small_contours_bridged",
    "visible room": "reference_visible local_room",
    "relaxed": "reference_visible local_room local_departure",
    "loose": "reference_visible sustained_separation",
    "standing away": "reference_visible localized_bridge",
    "constrained": "reference_visible converging_folds restriction_traced",
}, "shaped_seam broad_front padding", "Shaped underlayer / Hidden reference",
      "the named reference surface in this pose", unit="one surface relative to a named reference")
_rule("presentation", [51, 59, 72], "Fold presentation", "How is the part arranged as worn?", {
    "scrunched": "compressed_folds bunching_located",
    "rolled": "turned_edge roll_traced",
    "stacked": "repeated_folds stop_traced",
    "pushed up": "compressed_folds bunching_located repositioning_seen",
}, "raised_end wrinkles", "Fixed gathering / Turned edge",
      "the fold path, endpoint and any observed repositioning",
      exclude="entire_part smooth_extended no_fold_treatment")
_rule("scale", [50, 52], "Oversized appearance", "At which scale is enlargement supported?", {
    "component scale": "reference_visible dimension_located unusual_extent pose_checked",
    "whole garment": "reference_visible converging_proportions across_garment pose_checked layering_checked",
}, "nominal_size broad_shoulder open_front", "Pose / Padding or underlayer",
      "comparable proportions at the stated scale")
_rule("fullness", [53, 54], "Visible fullness", "Where does fullness depart from the reference?", {
    "localized fullness": "departure_traced peak_located reference_visible",
    "distributed fullness": "departure_traced peaks_distributed reference_visible",
}, "broad_front", "Sleeve crossing torso / Different layer",
      "the start, peak and owner of the projection")
_rule("projection", [53, 61], "Direction of projection", "In which direction does the part project?", {
    "forward": "profile reference_visible projects_forward",
    "backward": "profile reference_visible projects_backward",
    "lateral": "front_or_back reference_visible projects_laterally",
    "circumferential": "around_form reference_visible projects_around",
    "upward": "vertical_reference projects_up",
    "downward": "vertical_reference projects_down",
}, "full_front wide_profile", "Unresolved depth / Perspective",
      "a view resolving the proposed direction", unit="one instance of fullness")
_rule("structure", [54, 76], "Structured appearance", "What visible geometry appears structured?", {
    "held plane": "plane_traced", "angular ridge": "angular_ridge_traced",
    "molded curve": "molded_curve_traced",
}, "channel", "Grip / Support by another part", "the shape in this region", compatible="Fluid edge")
_rule("fluidity", [54, 72], "Fluid appearance", "What falling forms can be traced?", {
    "cascade": "cascading_paths", "hanging cowl": "suspended_u", "ripples": "ripple_paths",
}, "material_name", "Fixed folds / Flat depiction", "the falling paths", compatible="Structured plane")
_rule("proportion", [47, 55, 57, 59], "Composed proportions",
      "How do the first and second visible parts compare in this state?", {
          "short over long": "matched_pair common_axis traced_lengths first_shorter over",
          "long over short": "matched_pair common_axis traced_lengths first_longer over",
          "wide beside narrow": "matched_pair common_axis traced_widths first_wider",
          "fitted beneath flaring": "matched_pair fitted_first flaring_second underneath",
          "aligned terminations": "matched_pair common_axis both_ends aligned",
          "first extends beyond second": "matched_pair common_axis both_ends first_extends",
          "exposed strip": "matched_pair both_boundaries exposed",
      }, "single_endpoint overlap", "Different states / Hidden origin",
      "both participants together with named references", entities="relationship",
      unit="one ordered pairing without the inverse")
_rule("waist", [48, 56], "Waist landmarks", "Which waist landmark has its own support?", {
    "anatomical": "wearer_landmark convention_stated",
    "constructed": "piece_traced waist_join",
    "styling constraint": "restraint_path draws_in",
    "geometric": "torso_edges local_minimum wider_above wider_below",
    "release": "spread_begins owner_traced",
    "visual": "waist_context marker_traced",
}, "bow belt seam", "Decorative division / Concealed reference",
      "the independent landmark and its path")
_rule("length", [55, 57, 58], "Worn length and extent", "Which extent is supported?", {
    "main length": "main_origin main_hem continuous_path",
    "component length": "component_origin component_end continuous_path",
    "layer length": "layer_origin layer_end continuous_path",
    "visible extent": "visible_start visible_end",
    "maximum extension": "assembly_checked farthest_end contributor_traced",
    "anatomical coverage": "body_landmarks coverage_traced openings_checked",
    "visual ending": "surface_break ending_located",
    "high-low": "front_end back_end corresponding_origins rear_longer",
    "pooling": "floor_contact excess_on_floor",
    "trailing": "floor_contact rear_extension",
}, "diagonal_front exposed_strip tuck slit", "Concealed termination / Applied extension",
      "origin and matching terminal edge or visible limits", entities=_SCALES)
_rule("contribution", [47, 59, 69], "Origin of a visible effect",
      "Which design or presentation contribution has direct evidence?", {
          "built into the garment": "effect_located construction_traced produces_effect",
          "worn arrangement": "effect_located arrangement_traced produces_effect",
      }, "unusual_position folds_resemble_gathering", "Another layer / Transient movement",
      "the construction or worn arrangement producing this effect", entities=_SCALES,
      compatible="Both design and presentation can contribute")
_rule("movement", [54, 60, 61, 146], "Local movement",
      "What qualitative movement is supported within a continuous matched shot?", {
          "displacement": "same_edge continuous local_reference viewpoint_checked shifts",
          "deformation": "same_edge continuous local_reference viewpoint_checked rotation_checked shape_changes",
          "return": "same_edge continuous local_reference viewpoint_checked shifts returns",
          "recurrence": "same_edge continuous local_reference viewpoint_checked shifts comparable_cycles repeated",
          "shape retention": "same_edge continuous viewpoint_checked contact_checked outline_retained",
      }, "still turn cut playback_repeat", "Camera change / Different edge / Rotation",
      "a continuous matched shot covering this action", unit="one tracked part in one observed interval",
      entities=_SCALES)

# D69–D76. Each sign refers to the scoped part, path or junction only.
_rule("component_relation", [47, 55, 69], "Visible component relationship",
      "How does the first part relate to the second in this projection?", {
          "frames": "matched_parts borders_second",
          "extends beyond": "matched_parts both_edges projects_past",
          "crosses": "matched_parts paths_intersect",
          "adjacent": "matched_parts edges_side_by_side",
          "continues around": "matched_parts around_edge continuity_traced",
      }, "shared_motion matching_color", "Adjacent surface / Interrupted continuity",
      "the named parts and their paths in the same state", entities="relationship",
      unit="one ordered component pair")
_rule("line", [48, 70], "Visible line", "Can the visible line be traced?", {
    "visible line": "path_traced neighboring_surface",
    "stitch-like row": "path_traced neighboring_surface repeated_marks",
}, "point", "Fold / Printed line / Reflection", "a continuous portion against the neighboring surface")
_rule("stitching", [70], "Stitching", "Can thread segments be resolved?", {
    "stitching": "thread_segments spacing_resolved",
    "topstitching": "thread_segments spacing_resolved outer_face",
    "edgestitching": "thread_segments spacing_resolved follows_edge",
}, "parallel_lines repeated_marks", "Woven or printed marks", "thread detail in a close view")
_rule("join", [69, 70], "Physical join", "What establishes a physical junction here?", {
    "physical join": "meeting_edges junction_traced",
    "seam": "meeting_edges allowance_visible",
    "flat-felled seam": "meeting_edges folded_enclosure",
}, "line thread_segments color_division", "Folded ridge / Decoration",
      "meeting edges or the reverse of the junction", exclude="entire_path uninterrupted_single_surface")
_rule("line_role", [70], "Line function", "What does this line visibly do?", {
    "holds down": "path_traced layers_secured",
    "shapes": "path_traced intake_traced",
    "reinforces": "path_traced reinforcement_traced",
    "finishes": "path_traced termination_secured",
    "decorates": "path_traced ornament_resolved",
}, "bar_at_corner", "Decorative mark", "the affected parts along the line")
_rule("shaping", [71], "Shaping technique", "Which shaping technique is evidenced at the endpoints?", {
    "dart": "intake sewn_taper tip_traced",
    "double-ended dart": "intake sewn_taper two_tips wider_middle",
    "tuck": "fold_return secured_by_stitching",
    "released intake": "intake stitching_stops remaining_width opens_beyond",
    "shaped panel seam": "joined_edges redistributes_fullness",
    "princess seam": "joined_edges redistributes_fullness shoulder_or_armhole through_bust toward_waist",
}, "curved_line pressed_crease shadow", "Applied band / Partly secured pleat",
      "the intake, join and termination")
_rule("folds", [51, 72], "Visible fold treatment", "What effect is visible in this region?", {
    "scrunched": "compressed_folds bunching_located",
    "ruched appearance": "compression_line folds_relax",
    "pleated appearance": "organized_ridges",
    "accordion effect": "alternating_ridges_valleys",
    "sunray effect": "radiating_paths",
    "frill": "full_free_edge attachment_path",
    "drapery": "suspended_paths",
}, "stripe", "Printed lines / Shadow", "fold paths and their distribution")
_rule("fold_construction", [71, 72], "Fold construction",
      "What mechanism or fold family is supported by its attachment and returns?", {
          "gathering": "greater_length constrained_edge converging_folds opens_away",
          "shirring": "multiple_stitch_rows fabric_drawn_up",
          "smocking": "linking_stitches patterned_folds",
          "knife pleats": "repeated_returns same_direction",
          "box pleat": "opposed_returns face_known away_from_center",
          "inverted box pleat": "opposed_returns face_known toward_center",
          "cartridge pleats": "upright_loops individual_top_attachments",
          "released pleats": "organized_returns soften_below",
          "ruffle": "strip gathered_or_pleated shorter_attachment",
          "flounce": "longer_outer_curve cut_exposed",
      }, "even_spacing waves cowl", "Pressed folds / Gathered edge",
      "the affected attachment, fold returns or cut")
_rule("frill", [47, 69, 72, 73], "Frill contribution",
      "What does this free edge do in the composition?", {
          "frames opening": "attachment_traced free_edge frames_opening",
          "extends outline": "attachment_traced free_edge outer_contour",
          "tiered": "attachment_traced free_edge overlapping_tiers",
          "shoulder coverage": "attachment_traced free_edge covers_shoulder",
      }, "wavy_line", "Folded panel / Surface depiction",
      "the attachment, free edge and relevant contour", compatible="Decoration and silhouette contribution")
_rule("echo", [55, 72], "Fold echo", "Do two parts repeat a visible treatment?", {
    "repeated direction": "same_state distinct_parts first_paths second_paths direction_matches",
    "repeated concentration": "same_state distinct_parts first_paths second_paths concentration_matches",
}, "same_color", "Same component seen twice / Different treatment",
      "matched paths on both components", entities="relationship", unit="one pair of components")
_rule("substitution", [59, 73], "Component substitution", "Does another part take over a reference role?", {
    "substitution": "reference_role distinct_component role_demonstrated",
}, "cap_like coverage", "Trim alone / Resemblance", "the role performed by the substitute")
_rule("simulation", [73], "Visual simulation", "Is the means of imitation established?", {
    "simulation": "reference_resolved resemblance imitation_traced",
}, "apparent_v resemblance_only", "Actual component / Coincidental resemblance",
      "evidence of the means of imitation")
_rule("component", [69, 73], "Component identification", "Which component or edge can be traced?", {
    "apparent V": "converging_paths base_visible",
    "neckline": "neck_edge layer_traced",
    "V neckline": "neck_edge layer_traced converging_paths base_visible",
    "collar": "neck_path collar_section",
    "lapel": "turned_front roll_line",
    "notch": "collar_lapel_junction cutout",
    "peak": "collar_lapel_junction upward_point",
    "shawl outline": "neck_path continuous_sweep",
    "set-in sleeve": "armhole_join sleeve_head",
    "raglan": "sleeve_join runs_to_neck",
    "cut-on sleeve": "sleeve_traced body_continuity",
    "dropped shoulder": "low_join shoulder_reference",
    "cuff": "sleeve_end opening_finished",
    "strap": "strap_path anchors",
    "panel": "bounded_section",
    "yoke": "upper_section joins_or_supports_below",
    "overlay": "surface_beneath free_edge",
}, "coverage tab projecting_flap", "Fold / Applied trim / Printed division",
      "component boundaries and junctions")
_rule("opening", [73, 74], "Opening", "Is there a physical opening and what finishes it?", {
    "opening": "edges_traced separation_visible",
    "slit": "edges_traced separation_visible slit_end",
    "vent": "edges_traced separation_visible overlapping_extension",
    "placket": "edges_traced separation_visible finishing_band",
}, "deep_fold flap welt", "Deep fold / Simulation", "edge paths and a reveal or reverse view")
_rule("hardware", [74, 77], "Visible hardware detail", "What detail is visible at this position?", {
    "button-like": "disc_located",
    "slider": "slider_traced",
    "buckle": "frame_traced prong",
    "snap": "snap_halves",
}, "metallic_glint", "Printed detail / Reflection", "a close view of the position", unit="one visible position")
_rule("fastening", [74, 77], "Engaged fastening", "Is this fastening engaged here?", {
    "mated": "receiver_traced mating_part engaged",
    "zip": "track slider stops joined_teeth",
    "routed restraint": "route_traced secured_part tension_visible",
}, "disc knot loose_end metallic_pull", "Decoration / Unengaged mechanism",
      "the receiving part and engagement", unit="one eligible fastening position",
      exclude="whole_position separated_parts disengaged")
_rule("use", [74], "Observed operation", "Which use is demonstrated?", {
    "access": "hand_enters opening_traced",
    "adjustment": "route_traced continuous_action state_change",
    "fastening": "mating_parts continuous_action engages",
    "release": "mating_parts continuous_action disengages",
}, "hand_resting loose_strap", "Possible operation / Static wearing state", "the actual operation")
_rule("pocket", [74], "Pocket storage", "Does this opening lead into a storage pouch?", {
    "pocket": "opening_traced access_path pouch_traced",
    "patch pocket": "opening_traced access_path pouch_traced applied_piece",
    "welt pocket": "opening_traced access_path pouch_traced welt_traced",
}, "flap welt hand_enters", "Access to another layer / Fixed imitation",
      "the storage pouch and access path", exclude="entire_detail fixed_imitation storage_excluded")
_rule("edge", [57, 75], "Edge path", "What perimeter is visible?", {
    "straight": "perimeter_traced straight",
    "curved": "perimeter_traced curved",
    "scalloped": "perimeter_traced repeated_arcs",
    "serrated": "perimeter_traced repeated_points",
    "stepped": "perimeter_traced steps",
    "irregular": "perimeter_traced irregular",
}, "internal_line", "Applied trim / Occlusion", "the actual perimeter")
_rule("finish", [75], "Edge finish", "Which terminations and treatments are established?", {
    "turned": "same_fabric_turns",
    "faced": "shaped_piece_finishes_inside",
    "bound": "strip_wraps_edge",
    "piped": "projection_inserted_in_join",
    "raw": "exposed_cut_edge",
    "frayed": "loose_yarns body_origin",
    "secured": "securing_stitches",
}, "wavy_outline contrasting_line loose_ends", "Applied fringe / Surface line", "an exposed end or reverse")
_rule("support", [54, 76], "Internal support", "What specific internal support is visible?", {
    "padding": "interior_resolved padding_visible",
    "stiffened layer": "interior_resolved stiffened_layer_identified",
    "boning": "interior_resolved bones_traced",
    "hoop": "interior_resolved hoop_traced",
    "weight": "interior_resolved weight_located",
}, "held_shape channel projection", "External grip / Adjacent garment",
      "the actual support inside the target")
_rule("documentation", [50, 52, 59, 69, 72, 74, 76], "Attributed detail",
      "What does the source explicitly establish about this exact part?", {
          "reported construction": "exact_scope explicit_construction",
          "reported pattern development": "exact_scope method_on_form",
          "reported fit intention": "exact_scope explicit_fit_intent",
          "reported alternative configuration": "exact_scope explicit_alternative",
          "reported support": "exact_scope explicit_support",
          "reported function": "exact_scope explicit_function",
      }, "collection_credit similar_item", "Related product / Broader collection direction",
      "item-specific documentation", basis="claim")


_INCOMPATIBLE = {
    "geometry_proportion": (("first_shorter", "first_longer"), ("aligned", "first_extends")),
    "geometry_fold_construction": (("away_from_center", "toward_center"),),
    "geometry_movement": (("continuous", "cut"), ("continuous", "playback_repeat"),
                          ("continuous", "still")),
    "geometry_presentation": (("compressed_folds", "no_fold_treatment"),),
    "geometry_join": (("meeting_edges", "uninterrupted_single_surface"),),
    "geometry_pocket": (("pouch_traced", "storage_excluded"),),
    "geometry_fastening": (("engaged", "disengaged"),),
    "attachment": (("separated", "material_continuous"), ("separated", "joined_edges"),
                   ("separated", "engaged")),
}


def criteria(feature_id):
    """Machine-readable vocabulary. Each complete positive row supports one term."""
    text(feature_id)
    if feature_id not in FEATURES:
        raise ValueError("Unknown geometry feature")
    rows, weak, negative = _TESTS[feature_id]
    return dict(positive={label: list(row) for label, row in rows},
                insufficient=list(weak), negative=list(negative))


def assess(feature_id, cues):
    """Return keyword arguments for obs.record. A limitation explains unusable evidence."""
    rule = criteria(feature_id)
    definition = FEATURES[feature_id]
    if not isinstance(cues, dict) or set(cues) - {
        "signs", "visibility", "coverage", "limitation", "inapplicable"
    }:
        raise ValueError("Expected scoped geometry cues")
    signs = cues.get("signs", [])
    if not isinstance(signs, list):
        raise ValueError("Expected a list of observed signs")
    text(*signs)
    known = set(rule["insufficient"] + rule["negative"])
    for row in rule["positive"].values():
        known.update(row)
    if not set(signs) <= known or len(signs) != len(set(signs)):
        raise ValueError("Unknown or duplicate sign for this question")
    for field in set(cues) - {"signs"}:
        text(cues[field])
    if "inapplicable" in cues:
        if len(cues) != 1:
            raise ValueError("Separate ineligibility from inspection")
        return dict(status="not_applicable", reason=cues["inapplicable"])
    visibility = cues.get("visibility", "unavailable")
    if visibility not in _VISIBILITY or (signs and "visibility" not in cues):
        raise ValueError("Supply the feature-specific visibility")
    if visibility == "unexamined":
        if signs or "coverage" in cues:
            raise ValueError("Unexamined targets cannot have inspection evidence")
        return dict(status="not_examined", reason="Inspection unfinished or not attempted.")
    need = cues.get("limitation", definition["required_evidence"] + " " + definition["fallback"])
    if visibility not in ("clear", "partial", "conflicting"):
        return dict(status="not_observable", reason="Evidence " + visibility.replace("_", " ") + ".",
                    missing=need)
    if visibility == "conflicting":
        return dict(status="conflicting", reason="Matched sources disagree at this scope.",
                    alternatives=definition["alternatives"][:], missing=need)
    if not signs:
        return dict(status="not_observable", reason="No diagnostic cue supplied.", missing=need)
    observed = set(signs)
    positive = [k for k, row in rule["positive"].items() if observed.issuperset(row)]
    negative = rule["negative"] and observed.issuperset(rule["negative"])
    if any(observed.issuperset(pair) for pair in _INCOMPATIBLE.get(feature_id, ())):
        raise ValueError("Separate incompatible signs at this scope or flag conflicting sources")
    reason = "Observed " + ", ".join(s.replace("_", " ") for s in sorted(signs)) + "."
    if positive and negative:
        raise ValueError("Resolve contradictory signs or flag conflicting sources")
    if visibility == "clear" and positive:
        result = dict(status="present", value=", ".join(positive), reason=reason)
        if "limitation" in cues:
            result["uncertainty"] = need
        return result
    if visibility == "clear" and negative and "coverage" in cues:
        return dict(status="absent", negative_coverage=cues["coverage"], reason=reason)
    if negative and "coverage" not in cues:
        need = "Document complete inspection. " + definition["negative_evidence"]
    return dict(status="indeterminate", reason=reason, missing=need,
                alternatives=definition["alternatives"][:])


def examples():
    """Synthetic inputs only. Other pins belong to the evidence and observation caller."""
    return [
        dict(feature_id="attachment", cues=dict(visibility="clear", signs=["junction_traced", "joined_edges"]),
             expected_status="present"),
        dict(feature_id="attachment", cues=dict(visibility="partial", signs=["overlap", "shared_motion"]),
             expected_status="indeterminate"),
        dict(feature_id="geometry_fit", cues=dict(visibility="clear", signs=["reference_visible", "major_contours_followed"]),
             expected_status="present"),
        dict(feature_id="geometry_join", cues=dict(visibility="clear", signs=["line"]),
             expected_status="indeterminate"),
    ]
