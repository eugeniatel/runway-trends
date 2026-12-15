"""D01–D19, D23, D27, D29, D31. Test a proposed identity or visual form.

FORMS maps a term to (hierarchical path, one sufficient combination of
observed cues). These are conservative draft routes, not necessary conditions.
A missed cue leaves the proposition open. Terms can coexist on one object.
Use the same observed list for each form under consideration, with a separate
qualifier for each form. The primary identity describes an established object
as a whole. Keep all independent attributes on their own feature streams.
"""

from .core import Check, absent, definition, present, starter, uncertain

FORMS = {}


def _family(parent, entries):
    for label, cues in entries.items():
        if label in FORMS:
            raise ValueError("Ambiguous form key " + label)
        FORMS[label] = ((*parent, label), tuple(cues.split()))


_family((), {"garment": "clothing_body_traced", "footwear": "foot_base upper_secures_foot",
             "bag": "container_body mouth", "accessory": "wearable_object_traced"})
_family(("garment",), {
    "upper-body garment": "torso_coverage upper_edges_traced",
    "lower-body garment": "lower_coverage lower_edges_traced",
    "jacket or coat": "outer_body shaped_shoulders front_opening layer_room",
    "one-piece garment": "torso_body connected_waist lower_body",
    "bodywear": "body_contour coverage_edges",
})
UPPER = ("garment", "upper-body garment")
_family(UPPER, {
    "shirt or blouse": "upper_body finished_opening collar finished_sleeves",
    "T-shirt": "simple_torso finished_neck sleeves continuous_front",
    "tunic": "upper_body extended_below_hips visible_hem loose_cut",
    "sweater": "knit_shaping stitch_changes ribbed_edges",
    "sweatshirt": "substantial_pullover ribbed_cuffs ribbed_hem",
    "vest": "sleeveless_body layering_construction finished_armholes",
    "tank": "integrated_shoulders defined_armholes sleeveless_body",
    "camisole": "narrow_distinct_straps suspended_body upper_hem",
    "shell": "broad_shoulders conventional_armholes simple_torso sleeveless_body",
    "tube top": "strapless_edge continuous_torso_tube",
    "halter": "straps_to_neck neck_support",
    "one-shoulder": "single_shoulder_support asymmetric_cut displacement_excluded",
    "tailored waistcoat": "sleeveless_body shaped_fronts darts buttons welt_pockets",
    "corset reference": "fitted_panels vertical_channels waist_shaping",
    "bustier": "shaped_bust extended_fitted_torso",
})
_family(UPPER, {
    "shirt": "opposing_fronts placket collar separate_cuffs",
    "blouse": "upper_body gathered_neck released_volume gathered_sleeves",
})
_family((*UPPER, "shirt"), {
    "Western shirt": "shirt_body pointed_yoke shaped_chest_pockets snaps",
    "button-down": "shirt_body collar_point_buttons",
    "popover": "partial_placket continuous_lower_front shirt_collar yoke cuffs",
})
_family((*UPPER, "blouse"), {
    "pussy-bow blouse": "blouse_body neck_extensions bow_origin_traced",
    "surplice blouse": "blouse_body crossed_fronts V_outline",
})
_family(UPPER, {"polo": "partial_placket folded_collar ribbed_collar",
                "Henley": "partial_placket round_neck collarless",
                "shirt jacket": "shirt_construction jacket_construction same_piece"})
_family((*UPPER, "T-shirt"), {
    "ringer tee": "tee_body contrasting_neck_band contrasting_sleeve_bands",
    "graphic tee": "tee_body applied_imagery",
    "baby tee": "tee_body visible_short_hem close_fit",
})
_family((*UPPER, "sweater"), {
    "cardigan": "sweater_body front_edges_to_hem",
    "pullover sweater": "sweater_body continuous_front",
    "sweater vest": "sweater_body sleeveless_body finished_armholes",
})
_family((*UPPER, "sweatshirt"), {"hoodie": "sweatshirt_body hood_attached"})
_family(("garment", "jacket or coat"), {
    "tailored jacket": "shaped_fronts shoulder_structure darts front_opening",
    "trench reference": "storm_flap shoulder_tabs cuff_straps front_overlap",
    "bomber": "short_bloused_body ribbed_cuffs ribbed_waist",
    "trucker": "short_straight_body pointed_collar paired_chest_flaps angled_front_seams",
    "biker jacket": "asymmetric_zip snapped_lapels zipped_cuffs",
    "chore jacket": "boxy_body simple_collar applied_pockets straight_hem",
    "overcoat": "extended_outer_layer roomy_tailoring",
    "duffle": "substantial_body toggles hood_attached patch_pockets",
    "puffer": "outer_body inflated_compartments",
})
_family(("garment", "shoulder covering"), {
    "cape": "shoulder_support free_falling_panel arm_slits",
    "poncho": "head_opening both_shoulders open_sides",
})
LOWER = ("garment", "lower-body garment")
_family(LOWER, {
    "trousers": "two_leg_openings long_legs",
    "shorts": "two_leg_openings short_legs",
    "skirt": "one_lower_opening skirt_body",
    "skort": "shorts_body skirt_panel integrated_join",
    "culottes": "two_leg_openings wide_legs skirt_like_volume",
})
_family((*LOWER, "trousers"), {
    "jeans": "trouser_body five_pockets fly rivets rear_yoke",
    "cargo trousers": "trouser_body applied_thigh_pockets",
    "joggers": "trouser_body taper gathered_ankle",
    "leggings": "close_legs substantial_waistband ankle_openings",
})
_family((*LOWER, "skirt"), {
    "pencil skirt": "skirt_body fitted_hips narrowed_hem",
    "A-line skirt": "skirt_body gradual_widening",
    "wrap skirt": "skirt_body panel_overlap free_opening fastening_traced",
    "bubble skirt": "skirt_body rounded_hem turned_under",
})
_family(("garment", "one-piece garment"), {
    "dress": "torso_body connected_waist one_lower_opening dress_body",
    "jumpsuit": "torso_body connected_waist two_leg_openings long_legs",
    "romper": "torso_body connected_waist two_leg_openings short_legs",
    "bodysuit": "torso_body crotch_continuity brief_openings",
})
_family(("garment", "one-piece garment", "dress"), {
    "shirt dress": "dress_body shirt_body connected_waist one_lower_opening",
    "slip dress": "dress_body narrow_distinct_straps draped_body connected_waist one_lower_opening",
    "blazer dress": "dress_body tailored_front connected_waist one_lower_opening outerwear_excluded",
})
_family(("garment", "bodywear"), {
    "bra form": "cups underbust_edge support_band",
    "briefs": "pelvic_coverage brief_openings separate_waist",
    "socks": "separate_foot_covering lower_leg_coverage visible_top",
    "stockings": "separate_leg_covering thigh_top",
    "tights": "foot_enclosure joined_waist leg_continuity",
    "leg warmers": "independent_tubes lower_leg_coverage foot_free",
})
_family(("footwear",), {
    "pump": "low_opening continuous_forefoot exposed_instep",
    "lace-up shoe": "shoe_body laces_secure_upper",
    "sandal": "exposed_foot securing_bands",
    "backless footwear": "foot_base rear_open",
    "sneaker": "athletic_upper athletic_sole",
    "boot": "foot_base continuous_shaft",
    "loafer": "slip_on substantial_forefoot",
    "ballet flat": "ballet_opening low_flat_profile",
    "Mary Jane": "shoe_body instep_bridge",
    "slingback": "rear_open strap_supports_heel",
})
_family(("footwear", "lace-up shoe"), {
    "Oxford": "laces_secure_upper panels_under_vamp",
    "Derby": "laces_secure_upper panels_over_vamp panels_open_outward",
})
_family(("footwear", "backless footwear"), {
    "slide": "rear_open securing_bands sandal_front",
    "mule": "rear_open continuous_forefoot",
})
_family(("footwear", "boot"), {
    "Chelsea boot": "continuous_shaft close_ankle elastic_side_panels",
    "Western boot reference": "continuous_shaft shaped_opening pull_tabs ornamental_stitching angled_heel",
    "boot-sandal": "continuous_shaft securing_bands foot_base exposed_foot",
})
_family(("bag",), {
    "tote": "generous_body broad_access paired_handles",
    "satchel": "container_body defined_front flap",
    "doctor's bag": "deep_body hinged_mouth",
    "bucket": "vertical_volume defined_base mouth",
    "hobo": "suspended_sag curved_upper_edge container_body",
    "clutch": "compact_container direct_support_design",
    "pouch": "yielding_body mouth",
    "frame purse": "rigid_mouth container_body",
    "ring-handle purse": "container_body ring_connection finger_load",
    "chain wallet": "wallet_compartments chain_attached",
    "saddle": "container_body curved_lower_body flap",
    "market": "shopping_form openwork_body",
    "backpack": "rear_body paired_shoulder_straps",
    "belt bag": "container_body belt_support",
    "messenger": "container_body long_strap flap",
})
_family(("accessory", "jewelry"), {
    "earring": "ear_ornament support_at_ear",
    "hoop": "support_at_ear curve_returns_to_ear",
    "drop earring": "support_at_ear below_lobe",
    "necklace": "neck_ornament path_around_neck",
    "wrist ornament": "wrist_contact distinct_band",
    "bangle": "wrist_contact rigid_closed_loop",
    "cuff": "wrist_contact rigid_band visible_gap",
    "ring": "finger_band surrounds_digit",
    "hand chain": "finger_anchor wrist_anchor linked",
    "brooch": "applied_ornament pin_traced",
    "anklet": "independent_loop ankle_contact shoe_strap_excluded",
})
_family(("accessory",), {
    "watch": "wrist_contact timepiece_housing dial",
    "belt": "waist_band fastening_traced",
    "scarf": "draped_strip cloth_edges_traced",
    "glove": "hand_coverage finger_sections",
    "mitten": "hand_coverage shared_finger_compartment",
    "eyewear": "lens_field bridge temples",
    "hair clip": "clip_jaws hair_anchor",
    "bag charm": "suspended_ornament host_connector",
})
_family(("accessory", "headwear"), {
    "boater": "flat_crown straight_surrounding_brim",
    "bucket hat": "soft_crown sloping_brim",
    "baseball cap": "shaped_crown front_visor",
    "balaclava": "close_head_neck_cover face_opening",
})
_family(("carried object",), {
    "fan": "radiating_ribs pivot_handle fan_leaf",
    "umbrella": "shaft canopy ribs",
    "book": "bound_pages covers",
})

# Look-alikes are useful observations even where none of the routes succeed.
CONTEXT = ("color_change", "single_button", "ribbing", "hood", "waist_tie", "hem_hidden",
           "single_lapel", "tucked_top", "gathered_hem", "vertical_fold", "shared_pattern",
           "ankle_strap", "notch", "strap", "grip", "chain", "handle", "watch_links",
           "rectangular_face", "matching_trim", "movement", "open_toes", "bow")
OBSERVED = sorted({cue for _, cues in FORMS.values() for cue in cues} | set(CONTEXT))
VISUAL = dict(form=tuple(FORMS), observed=OBSERVED)
# These describe contributing forms, details or references only. A confirmed
# upper or closure may coexist with a different primary object identity.
REFERENCES = {"corset reference", "trench reference", "Western boot reference",
              "halter", "one-shoulder", "Mary Jane", "slingback", "bra form"}
CLAIM = dict(source_scope=("collection", "appearance", "entity"), exact_match=bool,
             assertion=("names", "excludes", "silent"))
EXCLUDE = dict(all_regions_inspected=bool, exclusion=str)


def _test(form, seen):
    return [cue for cue in FORMS[form][1] if cue not in seen]


def form_presence(rule, data, basis):
    form = data.get("form")
    if not form:
        raise ValueError("Name the form under examination")
    if basis == "claim":
        if set(data) - ({"form"} | set(CLAIM)):
            raise ValueError("A reported form cannot rely on visual cues")
        if data.get("source_scope") in ("appearance", "entity") and data.get("exact_match"):
            if data.get("assertion") == "names":
                return present(form, "A matched source explicitly names this form at the stated scope.")
            if data.get("assertion") == "excludes":
                return absent("Explicit source exclusion of " + form, "Exclusion matches the exact subject.")
        return uncertain(rule, "An explicit statement on the exact subject.",
                         "The source does not settle this form here.", ["Other subject", "Unspecified form"])
    if set(data) & set(CLAIM):
        raise ValueError("Keep attributed forms on the claim basis")
    missing = _test(form, data.get("observed", ()))
    if not missing:
        if data.get("exclusion"):
            raise ValueError("Resolve competing readings before proposing this form")
        return present(form, "Traced " + ", ".join(FORMS[form][1]).replace("_", " ") + ".")
    if data.get("all_regions_inspected") and data.get("exclusion"):
        return absent(data["exclusion"], "Full regional inspection excludes " + form + ".")
    return uncertain(rule, "Inspect " + ", ".join(missing).replace("_", " ") + ".",
                     f"Defining features of {form} remain unresolved.")


def identity(rule, data, basis):
    candidate = data.get("form")
    if not candidate:
        raise ValueError("Name the candidate identity")
    if not data.get("whole_object_traced"):
        return uncertain(rule, "Establish the complete physical boundary and fit of this identity.")
    seen = data.get("observed", ())
    path = FORMS[candidate][0]
    missing = _test(candidate, seen)
    if missing and path[:2] == UPPER and path[2:3] in (("shirt",), ("blouse",)):
        if _test(path[2], seen):
            path = FORMS["shirt or blouse"][0]
    for index in reversed(range(len(path))):
        term = path[index]
        if term in FORMS and term not in REFERENCES and not _test(term, seen):
            limits = {}
            if term != candidate:
                limits = dict(alternatives=[candidate], uncertainty="Only the broader identity is supported.",
                              missing=("Inspect " + ", ".join(missing).replace("_", " ") + "."
                                       if missing else "Identify the whole item beyond the reference."))
            return present(" > ".join(path[:index + 1]), "Whole-object cues support " + term + ".", **limits)
    if candidate in REFERENCES:
        return uncertain(rule, "Establish the whole-object type separately from this reference.")
    return uncertain(rule, "Inspect " + ", ".join(missing).replace("_", " ") + ".")


CHECKS = {
    "form_presence": starter("form_presence", {**VISUAL, **CLAIM, **EXCLUDE}, form_presence),
    "garments_identity": Check(
        definition("Primary object identity", "Object classification",
                   "Which identity is supported for the established object as a whole?",
                   "D01 D02 D03 D04 D06 D07 D08 D09 D10 D11 D13 D14 D15 D17 D18 D19 D23 D27 D29 D31 D34 D39",
                   "One established physical object",
                   "Trace whole-object boundaries and a coherent combination of defining features.",
                   ["Component reference", "Different subtype", "Integrated form"],
                   "Retain the deepest supported parent and independent attributes.",
                   variants=FORMS, entities=("physical_item",),
                   exclusions=["Isolated detail", "Attributed origin", "Styling alone"],
                   combinations=["Contributing forms", "Transformations"]),
        dict(VISUAL, whole_object_traced=bool), identity),
}
