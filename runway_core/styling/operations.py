"""D16, D32. Candidate operations require independent visual discriminators.

These are sufficient cue routes for a draft, not necessary conditions for
every possible case. Use a separate proposition per operation. The caller
has to inspect each cue, including whether the comparison is meaningful.
No operation test counts physical objects or identifies an original designer.
"""

from .checks import names

# Even supported visual differences (e.g. scale) need further evidence
# before assigning a construction or change of design.
TESTS = {
    "hybridization": ("first_form", "second_form", "combined_structure"),
    "integration": ("constituents", "fixed_join"),
    "false_layering": ("apparent_layers", "single_host", "simulation_resolved"),
    "trompe_l_oeil": ("apparent_feature", "depicting_surface", "simulation_resolved"),
    "deconstruction": ("reference_structure", "exposed_or_disrupted_structure"),
    "reconstruction": ("identifiable_source_structures", "reassembly_traced"),
    "displacement": ("original_position", "relocated_element"),
    "inversion": ("orientation_markers", "reversed_orientation"),
    "fragmentation": ("recognizable_fragment", "free_boundaries", "concealment_excluded"),
    "exaggeration": ("aligned_scale", "enlargement"),
    "reduction": ("full_region", "reduced_or_removed", "concealment_excluded"),
    "conversion": ("mechanism_traced", "alternate_configuration_demonstrated"),
    "modularity": ("distinct_units", "release_demonstrated"),
    "repetition": ("repeated_components", "single_host", "ordinary_layers_excluded"),
    # These two visual routes deliberately stop at surface appearance.
    # Material substitution or imitation needs a material identification.
    "apparent_surface_substitution": ("reference_surface", "contrasting_surface", "same_form"),
    "structural_contradiction": ("reference_behavior", "sustained_contrary_behavior"),
    "functional_displacement": ("identified_object", "alternative_use_traced"),
    "modular_assembly": ("distinct_units", "connecting_interface"),
    "surface_resemblance": ("reference_surface", "corresponding_surface_cues"),
    "structural_inversion": ("interior_identified", "exterior_position", "separate_pouch_excluded"),
    "structural_softening": ("retained_structure", "wall_collapse", "grip_only_excluded"),
    "concealed_construction": ("support_identified", "covering_structure_traced"),
    "category_fusion": ("two_functions", "connecting_interface"),
    "scale_transformation": ("same_form", "aligned_scale", "size_difference"),
    "repetition_across_objects": ("distinct_objects", "shared_distinctive_motif"),
    "functional_concealment": ("function_demonstrated", "covering_structure_traced"),
    "object_reconstruction": ("identifiable_source_objects", "reassembly_traced"),
}
# A traced physical arrangement supplies evidence for a built-in
# contribution. A different presentation or a mechanism alone cannot.
BUILT_IN = {"integration", "false_layering", "trompe_l_oeil", "reconstruction",
            "object_reconstruction", "concealed_construction", "functional_concealment"}


def discriminators(value):
    if value != [] and set(names(value)) - {test for tests in TESTS.values() for test in tests}:
        raise ValueError("Unrecognized transformation discriminator")


def operation(cues):
    if not all(cues.get(k) for k in ("reference", "retained", "change", "aligned", "operation")):
        return None
    candidate = cues["operation"]
    if set(TESTS[candidate]) <= set(cues.get("observed", [])):
        return candidate
    return None
