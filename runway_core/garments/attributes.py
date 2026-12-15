"""One qualified feature at a time, independent of primary object identity.

The target is the variant to test. Each route is sufficient for a draft
given the supplied visual judgments. A failed conjunction never excludes
another route or establishes absence. Inspect compatible variants separately.
"""

from .core import BAG, PART, SHOE, Check, definition, present, uncertain

CHECKS = {}
ROUTES = {}
GARMENT = "One garment or apparent form at the stated region"
ACCESSORY = "One visible element on the specified side and region"


def add(key, name, parent, decisions, unit, question, evidence, alternative, fallback,
        routes, context="", *, entities=PART):
    routes = {label: tuple(words.split()) for label, words in routes.items()}
    options = sorted({cue for route in routes.values() for cue in route} | set(context.split()))
    full_key = "garments_" + key
    ROUTES[full_key] = routes

    def evaluate(rule, data, basis):
        target = data.get("target")
        if target is None:
            raise ValueError("Specify one target variant")
        seen = data.get("observed", ())
        missing = [cue for cue in routes[target] if cue not in seen]
        if missing:
            return uncertain(rule, evidence + " Check " + ", ".join(missing).replace("_", " ") + ".")
        return present(target, "Traced " + ", ".join(routes[target]).replace("_", " ") + ".")

    CHECKS[full_key] = Check(
        definition(name, parent, question, decisions, unit, evidence, alternative, fallback,
                   entities=entities, variants=routes, exclusions=[s.replace("_", " ") + " alone"
                                                                 for s in context.split()],
                   supporting=[label + " requires " + ", ".join(route).replace("_", " ")
                               for label, route in routes.items()]),
        dict(target=tuple(routes), observed=options), evaluate)


add("upper_detail", "Upper garment detail", "Upper body", "D01 D02 D03 D06", GARMENT,
    "Which local feature remains visible even if the garment is concealed?",
    "Trace the actual neckline, opening or surface at the stated layer.",
    ["Fold", "Simulated opening", "Separate layer"], "Keep the visible edge without naming an owner.",
    {"apparent V": "converging_edges V_base", "crew neck": "round_neck_edge neck_base",
     "collar": "neck_join falling_section", "button row": "aligned_buttons",
     "button-down": "collar_points point_fastening", "full opening": "opening_edges to_hem",
     "partial placket": "finished_strip chest_endpoint continuous_lower_front",
     "hood": "head_covering neck_origin", "cuff": "finished_band sleeve_end",
     "chest pocket": "chest_position pocket_edge pocket_mouth",
     "ribbing": "repeated_ridges", "knit construction": "intermeshing_loops stitch_path"},
    "skin_tone contrast buttons")
add("shoulder_coverage", "Shoulder coverage", "Upper body", "D04 D06 D28",
    "One shoulder in the observed state", "How much of this shoulder is visibly covered?",
    "Locate both the shoulder extent and the actual fabric boundary.",
    ["Displaced shoulder", "Overlying layer"], "Preserve the exposed segment only.",
    {v: "shoulder_landmarks fabric_extent_" + v for v in ("full", "partial", "minimal", "none")},
    "slipped_edge")
add("upper_support", "Upper support", "Upper body", "D04 D06", GARMENT,
    "Where can support be traced?", "Follow loaded straps or panels to their bearing point.",
    ["Neckline height", "Decorative strap"], "Retain visible path only.",
    {"shoulder": "loaded_section over_shoulder", "neck": "loaded_section behind_neck",
     "torso": "fitted_torso support_traced"}, "high_neck bare_shoulder")
add("upper_construction", "Armhole and strap construction", "Upper body", "D04 D06", GARMENT,
    "Which strap or armhole structure is traceable?",
    "Check the back, underarm and connection of straps to the torso.",
    ["Displaced sleeve", "Independent band"], "Keep observed shoulder coverage.",
    {"sleeveless": "finished_armhole underarm_traced sleeve_excluded",
     "racerback": "rear_view shoulder_sections converge_center_back",
     "crossed straps": "both_strap_paths back_crossing",
     "strapless": "upper_edge_traced full_support_region straps_excluded",
     "one shoulder": "asymmetric_cut second_shoulder_checked displacement_excluded",
     "narrow straps": "distinct_straps narrow_relative_width",
     "broad integrated sections": "broad_relative_width torso_continuity"}, "exposed_arm")
add("outer_construction", "Outerwear details", "Jacket or coat", "D07 D08", GARMENT,
    "Which outerwear construction detail is supported?",
    "Follow the panel, opening or compartment on this form.",
    ["Decorative buttons", "Surface pattern"], "Retain only the local feature.",
    {"double-breasted": "substantial_overlap parallel_fastening_positions",
     "quilted": "repeated_compartments stitching_traced",
     "puffer": "inflated_compartments visible_volume",
     "storm flap": "upper_overlay flap_edge shoulder_origin",
     "cuff strap": "band_at_cuff anchors_traced"}, "two_button_rows puffiness")
add("hem", "Visible hem landmark", "Garment length", "D07 D09 D10", GARMENT,
    "Where does the visible hem end in this region?",
    "Locate the actual hem against a wearer landmark on the same side.",
    ["Tucked edge", "Boot opening", "Covering layer"], "Report only visible extent.",
    {name.replace("_", " "): "hem_edge " + name for name in
     ("waist", "hip", "thigh", "knee", "upper_calf", "midcalf", "lower_calf", "ankle", "foot", "floor")},
    "boot_top concealed_edge")
add("leg_profile", "Leg profile", "Lower body", "D09",
    "One trouser leg", "How does width change along this leg?",
    "Compare thigh, knee and hem on one leg with pose and projection checked.",
    ["Stride", "Fold", "Foreshortening"], "Keep the visible width relation.",
    {label: "same_leg thigh_knee_hem pose_checked " + cue for label, cue in {
        "straight": "similar_knee_hem", "tapered": "progressive_narrowing",
        "wide": "sustained_width", "flare": "widening_below_knee",
        "barrel": "rounded_thigh narrowing_to_hem", "skinny": "close_throughout"}.items()})
add("skirt_profile", "Skirt outline", "Lower body", "D10 D11", GARMENT,
    "Which local shape is supported?", "Trace the outline from hip to hem.",
    ["Pleat opening in motion", "Underlayer volume"], "Keep the visible segment.",
    {"straight": "outline_traced consistent_width", "pencil": "outline_traced fitted_hips narrowing",
     "A-line": "outline_traced gradual_widening", "bubble": "rounded_hem turned_under",
     "trumpet": "fitted_upper lower_flare above_knee_onset",
     "mermaid": "fitted_upper lower_flare knee_or_lower_onset"})
add("skirt_detail", "Skirt construction", "Lower body", "D10", GARMENT,
    "Which panel, opening or closure detail is traceable?",
    "Trace the edge independently of silhouette and any tie.",
    ["Decorative tie", "Fold", "Fixed overlap"], "Keep the visible tie or overlap separately.",
    {"tie": "tie_ends", "overlap": "superimposed_panel_edges", "opening": "free_edges opening_path",
     "working tie": "tie_ends tie_to_opening fastening_demonstrated",
     "fixed overlap": "superimposed_panel_edges fixed_join_traced",
     "wrap": "superimposed_panel_edges opening_path fastening_demonstrated",
     "godet": "insert_wedge wedge_seams", "pleating": "repeated_controlled_folds",
     "gathering": "fullness_compressed joining_edge", "bias cut": "grain_resolved diagonal_cut",
     "button closure": "button_and_hole fastening_demonstrated"}, "knot flare")
add("bodywear", "Bodywear reference", "Specialized clothing", "D04 D13", GARMENT,
    "Which structural cue supports a specialized reference?",
    "Trace coverage, supports and openings apart from documented function.",
    ["Decorative harness", "Attached lining", "Ordinary fitted top"], "Keep coverage and openings.",
    {"garter support": "waist_anchor straps_traced stocking_connection",
     "crinoline support": "support_hoops under_skirt", "full slip form": "underlayer shoulder_support below_hips",
     "half slip form": "underlayer waist_support separate_edges",
     "corsetry reference": "vertical_channels fitted_panels waist_shaping",
     "fishnet": "open_geometric_mesh", "thong form": "rear_view minimal_rear_coverage"},
    "lace lifted_drapery close_fit")

add("toe_box", "Toe construction", "Footwear", "D19 D20", SHOE,
    "Which toe construction is apparent?", "Trace panel boundaries and projecting volume.",
    ["Painted contour", "Reflection"], "Keep outline independent of structure.",
    {"cap": "cap_boundary overlay_edge", "apron": "raised_front_seam apron_path",
     "reinforced appearance": "overlay_edge added_volume", "extended": "toe_reference projection_beyond",
     "sculptural": "multi_angle irregular_projection", "plain": "entire_box_checked uninterrupted_surface"},
    "protective_appearance")
add("shoe_structure", "Upper and sole details", "Footwear", "D19 D20", SHOE,
    "Which construction is visible independently of shoe type?",
    "Trace openings, fasteners and load-bearing bands.",
    ["Separate sock", "Decorative knot", "Ornament"], "Keep observed geometry.",
    {"instep strap": "instep_bridge anchors_traced", "slingback": "heel_strap rear_open support_traced",
     "ankle strap": "ankle_encircled anchor_to_shoe", "T-bar": "longitudinal_bar transverse_connection",
     "thong": "post_between_toes shoe_anchor", "D'Orsay": "side_view arch_cutout",
     "backless": "rear_open heel_unenclosed", "broguing": "decorative_perforations",
     "buckle fastening": "buckle strap_engaged", "lace-up": "laces eyelets closing_path"},
    "bow visible_buckle")
add("heel_shape", "Heel geometry", "Footwear", "D21", SHOE,
    "Which shape can be traced through the rear support?",
    "Resolve the profile and rear support contour from upper to ground.",
    ["Partial support", "Projected overlap"], "Keep the visible portion and elevation separate.",
    {label: "profile full_support_contour " + cue for label, cue in {
        "block": "broad", "stiletto": "long very_narrow", "kitten": "short slender",
        "cone": "tapers_down", "spool": "narrow_waist wider_base", "flared": "widens_down",
        "Cuban": "substantial angled", "wedge": "continuous_support", "inverted": "reversed_profile",
        "sculptural": "irregular_volume alternate_angle"}.items()}, "frontal_view")
add("heel_visibility", "Rear support visibility", "Footwear", "D21", SHOE,
    "What portion of the support is exposed below the upper?",
    "Check the exposed span and locate each obstruction.",
    ["Clothing occlusion", "Built-in concealment"], "Keep visible extent without inferring a mechanism.",
    {"exposed": "profile support_edges_visible", "partly hidden": "visible_segment obstruction_edge",
     "blocked by garment": "garment_boundary crosses_support",
     "concealed construction": "revealing_angle internal_support_traced enclosing_upper"},
    "short_visible_heel")
add("elevation", "Apparent rear elevation", "Footwear", "D21", SHOE,
    "How high is the rear relative to the forefoot?",
    "Locate both bearings, ground and foot angle in profile.",
    ["Obscured heel", "Raised forefoot"], "Record the exposed support only.",
    {"raised": "profile forefoot rear ground raised_foot_angle",
     "level": "profile forefoot rear ground level_foot_angle"}, "frontal_view short_visible_heel")
add("sole", "Forefoot and sole", "Footwear", "D21", SHOE,
    "What is visible under the forefoot or along the sole?",
    "Trace sole boundaries for thickness and local construction.",
    ["Foreshortening", "Shadow"], "Keep the visible sole segment.",
    {"thin": "profile forefoot_ground thin_sole", "platform": "profile forefoot_ground raised_forefoot",
     "flatform": "profile forefoot_ground raised_forefoot equal_rear_height",
     "lugged": "base_view projecting_tread", "rocker": "profile curved_bearing",
     "rope-like": "cord_like_edge", "stacked": "distinct_sole_layers"})
add("shaft_fit", "Shaft fit", "Boot shaft", "D22", SHOE,
    "How does the shaft fit along the leg?", "Compare the connected shaft at multiple leg landmarks.",
    ["Sock", "Gaiter", "Separate leg panel"], "Retain apparent leg covering only.",
    {v: "foot_continuity multiple_landmarks " + k for v, k in {
        "close": "follows_leg", "tubular": "straight_walls", "flared": "widens_up",
        "loose": "visible_ease"}.items()})
add("shaft_treatment", "Shaft treatment", "Boot shaft", "D22", SHOE,
    "What shaping is visible along the connected shaft?",
    "Trace folds, gathering seams and turned edges on the boot.",
    ["Separate covering", "Relaxed excess"], "Keep the visible folds.",
    {"slouch": "foot_continuity relaxed_folds", "ruched": "foot_continuity folds gathering_seam",
     "folded edge": "foot_continuity turned_edge", "smooth": "foot_continuity uninterrupted_surface"},
    "wrinkles")

add("bag_construction", "Bag opening and hardware", "Bag", "D23 D26", BAG,
    "Which bag component can be traced?", "Resolve the component and where it connects to the body.",
    ["Applied ornament", "Exposed lining"], "Keep the visible body and hardware separate.",
    {"zip": "teeth slider mouth", "flap": "panel_hinge covers_mouth", "clasp": "mating_parts mouth",
     "drawstring": "cord_path gathers_mouth", "frame": "rigid_mouth hinge",
     "lock": "locking_hardware mounting", "base": "bottom_plane edges",
     "compartment": "access_path internal_boundary", "lining": "inner_panel continuous_join"},
    "hanging_cord second_handle")
add("bag_geometry", "Container geometry", "Bag", "D23", BAG,
    "What outline or volume is supported?", "Trace body edges apart from local grip deformation.",
    ["Compressed outline", "Unseen end profile"], "Keep the visible outline only.",
    {"east–west": "edges elongated_horizontal", "north–south": "edges elongated_vertical",
     "crescent": "edges stable_concavity", "dome": "edges rounded_top broad_base",
     "trapezoid": "edges parallel_bases sloping_sides",
     "cylinder": "end_profile circular_section depth", "cuboid": "end_profile rectangular_planes depth"},
    "wide_front")
add("bag_behavior", "Container deformation", "Bag", "D23 D32", BAG,
    "How does the bag hold or change shape?", "Compare the body with contact, suspension and handling.",
    ["Contents", "Temporary squeeze"], "Keep local deformation without inferring inherent structure.",
    {"compressed": "grip local_distortion", "folded": "body_doubles_back",
     "soft appearance": "handling_change shape_change", "slouch": "suspension pronounced_sag",
     "structured appearance": "retained_planes retained_edges handling_change",
     "semi-structured appearance": "retained_sections collapsing_sections",
     "padded appearance": "raised_compartments pillow_volume"}, "squeeze")
add("container", "Container body", "Bag arrangement", "D23 D26 D31", "One candidate container body",
    "Is a distinct container form visible?", "Trace the visible body and its mouth or bounded volume.",
    ["Lining", "Panel", "Prop"], "Keep the visible section and unresolved owner.",
    {"container form": "body_boundary mouth", "apparent nested body": "inner_boundary enclosing_body volume"},
    "shared_grip multiple_handles")
add("assembly", "Container assembly", "Bag arrangement", "D26 D29 D32",
    "One candidate assembly in the current state", "Are these bodies physically connected?",
    "Trace the connector or join between identified bodies.",
    ["Shared grip", "Nested but unattached"], "Preserve separate forms and arrangement.",
    {"connected": "distinct_bodies connector_traced both_anchors",
     "fixed": "distinct_bodies continuous_join", "modular": "distinct_bodies both_anchors release_demonstrated"},
    "shared_grip adjacency", entities=("relationship",))
add("jewelry", "Ornament structure", "Jewelry", "D27 D28 D29", ACCESSORY,
    "What kind of ornament or link is visible at this location?",
    "Locate the ornament, its construction, support and visible extremity.",
    ["Garment trim", "Handle", "Multiple turns of one chain"], "Keep placement, shape and visible rows.",
    {"linked chain": "interlocking_links", "pendant": "suspension_point focal_drop",
     "multiple rows": "distinct_rows", "torque": "neck_arc rigid_appearance open_ends",
     "stud": "at_ear direct_ornament", "dangle": "at_ear articulated_drop",
     "ear cuff": "outer_ear wrapping_form", "open cuff": "wrist_band gap_traced",
     "timepiece": "housing dial", "signet form": "finger_band defined_face",
     "multi-finger structure": "connected_structure multiple_digits",
     "ring handle": "finger_loop bag_connection load_traced",
     "brooch": "applied_ornament pin_fastening"}, "watch_links rectangular_detail")
add("accessory_support", "Accessory support", "Wearable accessory", "D27 D29 D31", ACCESSORY,
    "Where does the element receive support?", "Trace the support path from the element to its anchor.",
    ["Integrated trim", "Nearby accessory", "Projected contact"], "Keep the visible placement.",
    {label: "path_traced load_at_" + label for label in
     ("ear", "neck", "head", "hair", "wrist", "finger", "waist", "ankle", "garment", "bag", "eyewear")},
    "overlap")
add("wearable_detail", "Wearable detail", "Wearable accessory", "D29", ACCESSORY,
    "Which independent detail can be resolved?", "Inspect coverage, support and the relevant endpoints.",
    ["Sleeve continuation", "Folded extension", "Garment hood"], "Keep attachment open.",
    {"fingerless": "hand_coverage partial_digit_exposure", "mitten": "shared_digit_compartment",
     "opera length": "glove_top above_elbow", "gauntlet": "glove_cuff flared_extension",
     "shield": "continuous_lens_field", "wraparound": "lens_side_curve",
     "visor": "projecting_front_brim", "surrounding brim": "continuous_crown_edge brim",
     "hair tie": "hair_bundle encircling_band", "waist cinch": "waist_band tension gathering",
     "neck bow": "neck_position loops knot", "veil": "head_support face_drape"})
add("accessory_surface", "Accessory appearance", "Surface", "D27 D30", ACCESSORY,
    "Which color or finish is visible on this component?",
    "Localize the surface and check lighting and reflection.",
    ["Colored reflection", "Printed effect"], "Keep appearance separate from documented composition.",
    {"gold-tone": "localized warm_yellow lighting_checked", "silver-tone": "localized pale_gray lighting_checked",
     "metallic-looking": "localized metallic_reflection lighting_checked",
     "stone-like": "localized faceted_effect", "cord-like": "localized cord_profile",
     "glossy": "localized specular_highlight"}, "gold_claim")
add("carried_role", "Carried object role", "Object role", "D29 D31", "One carried element",
    "Is this an object accessory, container or independent prop?",
    "Trace the host, handling, structure and evidence for use.",
    ["Unresolved box", "Concealed container"], "Keep the carried form without assigning a category.",
    {"host accessory": "host_identified connector_traced accessory_role",
     "prop": "independent_object prop_use container_excluded",
     "container": "mouth usable_body access_traced"}, "held_in_hand")
add("removability", "Designed removability", "Component capability", "D14 D26 D29",
    "One candidate component at its attachment", "Can this component be removed?",
    "Trace a complete releasable connection or observed full separation.",
    ["Partial opening", "Nonworking trim"], "Keep the connector and present attachment separate.",
    {"releasable": "full_connection_traced release_demonstrated",
     "interchangeable": "full_detachment replacement_fits"}, "zip loose_end")
add("coordination", "Coordination of distinct pieces", "Garment set", "D12 D14 D18",
    "One proposed group of independent pieces", "Do established pieces show corresponding treatment?",
    "Identify the independent pieces and trace a specific correspondence across them.",
    ["Single garment", "Hidden waist junction"], "Keep matching details without adding a set to inventory.",
    {"pattern": "independent_pieces corresponding_pattern",
     "trim": "independent_pieces corresponding_trim",
     "tailoring": "independent_pieces corresponding_tailoring"},
    "shared_color", entities=("relationship",))
