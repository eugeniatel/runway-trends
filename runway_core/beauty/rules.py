"""Edition 5, chapter 18. One visible question per rule.

Cue names are inputs for a localized inspection, not a trained classifier.
Only the named discriminator is tested. A negative requires all of the
context, the specific counterevidence AND documented whole-scope coverage.
"""

from dataclasses import dataclass

from ..observations.definitions import DEFINITIONS


@dataclass(frozen=True)
class Test:
    area: str
    decisions: str
    title: str
    context: str
    positive: str
    negative: str
    alternative: str
    fallback: str


# Context must hold for both directions. Positive cues are conjunctive.
# Separate questions let weaker descriptions survive a failed stronger test.
TESTS = {
    "regional_beauty": Test(
        "nails", "D205 D207", "Bright red nail field",
        "nail_boundary suitable_light adjacent_objects_checked", "bright_red_field_on_nail",
        "no_bright_red_on_plate_or_edges", "Color on a strap or bow", "Visible nail color"),
}


def _add(area, suffix, decisions, title, context, positive, negative, alternative, fallback):
    TESTS["beauty_" + suffix] = Test(area, decisions, title, context, positive, negative,
                                    alternative, fallback)


_add("hair", "hair_sweep", "D182 D187", "Backward sweep",
     "hairline_owned head_orientation", "strands_traced_backwards", "no_backward_path",
     "Headwear edge", "Strand direction in the visible section")
_add("hair", "hair_part", "D187", "Visible part",
     "hair_surface division_area_visible", "part_path directional_break", "unbroken_growth_field",
     "Reflected stripe", "Direction of visible sections")
_add("hair", "fringe", "D187", "Fringe over forehead",
     "forehead_landmark hair_origin", "crossing_strands lower_edge", "clear_forehead",
     "Graphic mark or hat edge", "Forehead contour")
_add("hair", "hair_below_shoulder", "D188", "Main hair edge below shoulder",
     "rear_view shoulder_line main_edge", "edge_below", "edge_at_or_above",
     "Outlying strand", "Visible endpoint without inferring a cut")
_add("hair", "hair_waves", "D189", "Waved path",
     "strand_group_resolved", "alternating_bends", "no_alternating_bends",
     "Ridge or moving highlight", "Visible grouping")
_add("hair", "braid", "D189", "Braid",
     "distinct_sections", "interlacing_crossings", "no_interlacing",
     "Rope-like bundle", "Ridged effect")
_add("hair", "ponytail", "D182 D190", "Ponytail",
     "gathering_area_resolved", "convergence bounded_free_length", "no_free_tail",
     "Loose lengths or returned mass", "Gathering without assigning a tie")
_add("hair", "bun", "D190", "Returned hair mass",
     "gathering_area_resolved", "returned_mass convergence", "no_returned_mass",
     "Loose folded length", "Bundle")
_add("hair", "hair_fastener", "D190 D213", "Visible engaged hair fastener",
     "hair_junction owner_traced", "fastener_edge engaged_restraint", "unrestrained_junction",
     "Eyewear arm or crossing line", "Transverse line")
_add("hair", "hair_band", "D191 D100", "Stable contrasting hair band",
     "hair_surface lighting_checked matched_turn", "fixed_color_boundary distinct_band",
     "no_fixed_band", "Traveling highlight", "Pale band in one projection")
_add("hair", "hair_sheen", "D191", "Hair sheen",
     "hair_surface lighting_checked", "coherent_reflection", "diffuse_throughout",
     "Pale pigment field", "Bright region without assigning product")
_add("hair", "hair_motion", "D192 D60", "Hair movement relative to the head",
     "same_section continuous_sequence head_reference camera_compensated",
     "relative_displacement", "stable_relative_position", "Head turn or camera motion",
     "Endpoint at a single instant")

_add("complexion", "even_field", "D193", "Locally even complexion field",
     "comparable_patches suitable_light texture_resolved", "low_visible_variation",
     "distinct_local_variation", "Lighting or processing", "Apparent uniformity only")
_add("complexion", "concealment", "D193", "Demonstrated concealment",
     "matched_reference same_site comparable_light", "underlying_mark_obscured",
     "underlying_mark_visible_unchanged", "Blur or change in lighting", "Apparent coverage")
_add("complexion", "sheen", "D194", "Broad complexion sheen",
     "field_boundary exposure_checked", "broad_reflection matched_turn", "diffuse_throughout",
     "Single flash point", "Isolated highlight")
_add("complexion", "particles", "D194", "Discrete reflecting points",
     "field_boundary exposure_checked", "separated_points stable_locations", "continuous_diffuse_field",
     "Specular streak", "Highlight field")
_add("complexion", "blush", "D195", "Blush-like sweep",
     "cheek_landmark suitable_light shadows_checked", "localized_hue_change sweep_direction",
     "no_hue_sweep", "Tonal gradient", "Local color change")
_add("complexion", "modeling", "D195", "Directional modeling effect",
     "facial_landmark suitable_light cast_shadow_excluded", "lightness_gradient traced_direction",
     "no_tonal_gradient", "Light direction", "Tone difference without attributing technique")

_add("eye", "eye_block", "D196", "Graphic eye block",
     "lid_state field_boundary", "filled_area graphic_edge", "no_graphic_area",
     "Stroke only", "Eye-area mark")
_add("eye", "eye_extension", "D196", "Graphic extension beyond outer corner",
     "lid_state outer_corner", "graphic_path beyond_corner", "no_extension_beyond_corner",
     "Drawn substitute for the outer corner", "Direction of the line")
_add("eye", "lowered_lid", "D198", "Lowered lid",
     "lid_boundary", "lowered_margin", "raised_margin", "Painted open eye", "Apparent eye image")
_add("eye", "eye_imagery", "D196 D198", "Eye-like surface imagery",
     "lid_boundary", "separate_eye_graphic surface_path", "no_eye_graphic",
     "Open eye", "Apparent shape independent of lid state")
_add("brow", "brow_low_contrast", "D197 D201", "Low brow contrast",
     "brow_location local_reference suitable_light", "weak_contrast", "strong_contrast",
     "Occlusion", "Apparent contrast without inferring bleaching")
_add("brow", "brow_fibers", "D197", "Visible brow fibers",
     "brow_location resolving_detail", "individual_fibers", "no_visible_strands",
     "Graphic arch", "Apparent brow outline")
_add("brow", "brow_arc", "D197", "Distinct graphic brow arc",
     "brow_location resolving_detail", "graphic_stroke curved_boundary", "no_graphic_arc",
     "Arch of hairs", "Visible arch")
_add("lashes", "lash_band", "D198", "Dark lash band",
     "row_boundary lid_state", "continuous_dark_line", "no_dark_band",
     "Individual spikes", "Local contrast")
_add("lashes", "lash_fibers", "D198", "Resolved lash fibers",
     "row_boundary lid_state resolving_detail", "separate_projecting_fibers", "no_visible_fibers",
     "Drawn spikes", "Marks at the lash line")
_add("lashes", "lash_addition", "D198", "Attached lash addition",
     "row_boundary lid_state resolving_detail", "distinct_piece visible_join",
     "no_visible_added_piece", "Long lashes or graphic spikes", "Apparent length")

_add("lips", "lip_outline", "D199", "Colored lip perimeter",
     "mouth_seam_identified", "outer_contour distinct_from_seam", "no_outer_contour",
     "Dark mouth opening", "Dark seam")
_add("lips", "overdraw", "D199", "Color extending beyond lip edge",
     "independent_lip_edge expression_checked", "color_beyond_edge", "color_confined",
     "Border obscured by pigment", "Outer colored contour")
_add("lips", "lip_fill", "D200", "Visible lip fill",
     "lip_interior seam_excluded suitable_light", "interior_color_field", "no_visible_fill",
     "Opening or surface reflection", "Local color without inferring product")
_add("lips", "lip_gloss", "D200", "Gloss-like lip effect",
     "lip_interior matched_frames exposure_checked", "repeated_surface_reflection",
     "diffuse_throughout", "Clipped highlight", "Bright point")
_add("lips", "lip_darker", "D201 D100", "Lip patch darker than both flanks",
     "same_image clean_patches both_flanks", "below_left below_right stable_displacement",
     "at_or_above_a_flank_stably", "Shadow or placement sensitivity", "Signed differences per flank")
_add("facial_hair", "stubble_effect", "D202 D203", "Stubble-like effect",
     "facial_region_resolved", "distributed_stippling", "no_stippling",
     "Painted dots or compression", "Contour or shadow")
_add("facial_hair", "facial_fibers", "D202 D203", "Visible facial hair fibers",
     "facial_region_resolved resolving_detail", "individual_strands projecting_paths",
     "no_visible_fibers", "Upper-lip contour or shadow", "Stubble-like or graphic effect")
_add("facial_hair", "facial_connection", "D202", "Moustache to beard connection",
     "connector_resolved", "continuous_fiber_path", "visible_break",
     "Shadow across a gap", "Supported regional fibers")

_add("nails", "nail_display", "D204", "Visible nail display",
     "digit_located", "plate_visible", "fully_concealed",
     "Glove tip", "Visible covering without inferring manicure")
_add("nails", "free_edge", "D204", "Nail projects past digit",
     "digit_endpoint nail_edge axis_usable", "beyond_tip", "ends_at_or_before_tip",
     "Foreshortening", "Visible edge")
_add("nails", "contrasting_tip", "D205", "Contrasting nail tip",
     "nail_boundary tip_and_base suitable_light", "distinct_tip_band",
     "no_tip_contrast", "Natural light edge", "Relative tip color without inferring a manicure")
_add("nails", "nail_ornament", "D206 D29", "Nail-supported ornament",
     "nail_boundary attachment_site", "ornament_join_on_nail", "no_nail_join",
     "Ring, cap or glove tip", "Projected shape")
_add("nails", "ornament_motion", "D206 D60", "Ornament swing relative to digit",
     "digit_reference same_ornament continuous_sequence camera_compensated", "independent_swing",
     "stable_relative_position", "Movement of the hand", "Hanging shape")
_add("body", "body_mark", "D208 D209", "Graphic body-region mark",
     "body_landmark", "bounded_imagery", "no_visible_image",
     "Shadow", "Local mark without assigning support")
_add("body", "skin_support", "D209 D137", "Mark carried on visible skin",
     "localized_mark substrate_resolved", "skin_continuity textile_excluded",
     "distinct_non_skin_carrier", "Imagery on netting", "Tattoo-like effect")
_add("body", "body_sheen", "D208", "Reflective body field",
     "body_landmark exposure_checked", "coherent_reflection matched_turn",
     "diffuse_throughout", "Flash", "Bright field")
_add("body", "body_hair", "D208", "Visible body hair arrangement",
     "body_landmark individual_strands", "organized_strand_direction",
     "no_visible_arrangement", "Textile pile", "Visible fibers")

_add("effect", "experimental", "D210 D59", "Experimental beauty treatment",
     "localized_effect", "unusual_form stated_rationale", "ordinary_comparison_resolved",
     "Familiar detail in a new projection", "Ordinary attributes at supported levels")
_add("pair", "continuity", "D184 D211 D212", "Connected cross-region field",
     "same_state boundary_traced", "visible_bridge", "visible_gap",
     "Matching hues across a hidden span", "Local fields")
_add("pair", "echo", "D185 D211 D212 D142", "Attribute echo",
     "same_state comparable_attribute", "shared_feature changed_scale_form_or_location",
     "no_shared_feature", "Coincidence without shared attribute", "Regional attributes")
_add("pair", "contrast", "D185 D211 D212 D142", "Attribute contrast",
     "same_state comparable_attribute", "resolved_difference", "resolved_agreement",
     "Exposure difference", "Separate attribute values")
_add("pair", "overlap", "D185 D211 D213 D214", "Projected beauty overlap",
     "same_state same_projection owners_traced", "foreground_edge interrupts_target",
     "uninterrupted_target", "Foreground passerby or aligned contours", "Relative position")
_add("pair", "contact", "D211 D213", "Visible contact",
     "same_state owners_traced depth_resolved", "meeting_surfaces deflection",
     "visible_gap", "Projected overlap", "Relative position")
_add("pair", "restraint", "D211 D213", "Physical restraint",
     "same_state owners_traced junction_resolved", "engaged_constraint tension_path",
     "free_separation", "Co-motion with wearer", "Contact or overlap")
_add("pair", "support", "D211 D213", "Load-bearing support",
     "same_state owners_traced depth_resolved", "contact load_path",
     "independent_clearance", "Mere contact", "Relative position")
_add("pair", "reconfiguration", "D214 D146", "Observed reconfiguration",
     "tracked_pair continuous_sequence landmark_aligned camera_compensated",
     "before_transition_after changed_relative_position", "unchanged_arrangement",
     "Changing projection during a turn", "Instantaneous overlap")
_add("pair", "outline", "D185 D215 D104", "Added projected outline",
     "same_projection fixed_fashion_objects common_landmarks", "outward_extension",
     "contained_in_outline", "Internal overlap", "Observed contours")


CLAIMS = {
    "beauty_credit": ("credit", "Artist credit", "Credit for a different role"),
    "beauty_intervention": ("intervention", "Reported intervention", "Visual effect alone"),
    "beauty_product": ("product", "Reported product", "Supplier credit alone"),
    "beauty_intent": ("intent", "Attributed styling rationale", "Observed coordination"),
    "beauty_execution": ("execution", "Reported shared execution", "Recurring appearance"),
}


def _definition(area, title, decisions, required, negative, alternative, fallback, *, claim=False):
    unit = {
        "nails": "One digit by wearer, hand or foot, side and state",
        "pair": "One localized participant pair, attribute, projection and state",
        "source": "One precisely attributed subject or region in its documented scope",
    }.get(area, "One wearer, " + area.replace("_", " ") + " region, side and state")
    return dict(
        preferred=title, parent="Beauty and grooming / " + area.replace("_", " "),
        question=f"Does the evidence establish {title.lower()} at this scope?",
        decisions=["D38", "D181", "D186", *decisions.split(), "D217", "D221", "D222"],
        aliases=[], variants=[], entities=(["region", "subject", "appearance"] if claim
                                          else ["relationship" if area == "pair" else "region"]),
        bases=["claim" if claim else "visual"], required_evidence=required,
        negative_evidence=negative, supporting=[required], exclusions=[alternative],
        alternatives=[alternative], combinations=[fallback], fallback=f"Retain {fallback.lower()}.",
        unit=unit, denominator=unit + " per eligible opportunity, including unresolved cases.",
        validation=f"Check missed and negative {title.lower()} proposals, location, side, "
                   f"evidence scope and confusion with {alternative.lower()}.",
    )


def _features():
    result = {"regional_beauty": DEFINITIONS["regional_beauty"]}
    for key, test in TESTS.items():
        if key == "regional_beauty":
            continue
        context = ", ".join(s.replace("_", " ") for s in test.context.split())
        required = ", ".join(s.replace("_", " ") for s in (test.context + " " + test.positive).split())
        result[key] = _definition(
            test.area, test.title, test.decisions, "Establish " + required + ".",
            "Inspect the whole scope with " + context + " and establish " +
            test.negative.replace("_", " ") + ".", test.alternative, test.fallback)
    for key, (_, title, alternative) in CLAIMS.items():
        result[key] = _definition(
            "source", title, "D183 D216", "Dated, located statement explicitly tied to this target.",
            "An explicit exclusion at precisely the same scope.", alternative,
            "the credit or wider direction at its own scope", claim=True)
    return result


FEATURES = _features()
