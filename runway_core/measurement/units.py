"""Edition 5 counting policies for frozen observation questions.

The target label is an operator's description. Identity comes from the
registered wearer, owner links, participants and question scope. A semantic
key is local to one event, rule, basis, qualifier, family and value selection.
No field derived from an answer or photograph defines the population.
"""

from importlib import import_module

from ..observations.definitions import DEFINITIONS, EDITION
from ..observations.storage import dump, text
from ..values import feature_spec, identity_path, value_kind


SIDES = ("left", "right")
BILATERAL = {"toe_exposure": "toe", "toe_division": "toe", "garments_toe_outline": "toe",
             "garments_shoulder_coverage": "shoulder", "garments_side_presence": "whole"}
WEARER_SIDE = BILATERAL.keys() | {
    "garments_shaft_extent", "garments_toe_box", "garments_shoe_structure", "garments_heel_shape",
    "garments_heel_visibility", "garments_elevation", "garments_sole", "garments_shaft_fit",
    "garments_shaft_treatment",
}
PART_SIDE = {"garments_leg_profile", "styling_scrunching", "styling_cuff_turn"}
DIGIT = {"regional_beauty", "beauty_nail_display", "beauty_free_edge", "beauty_contrasting_tip",
         "beauty_nail_ornament", "beauty_ornament_motion"}
BAGS = {"bag_support", "garments_bag_placement", "garments_bag_other_load", "garments_bag_scale",
        "garments_bag_geometry", "garments_bag_behavior", "garments_bag_construction"}
GROUPS = {"garments_assembly", "garments_coordination"}
# Fields and receiving boundaries are already the participants. A second
# location label does not add another pair. Local interfaces differ by place.
FIELD_PAIRS = {"styling_color_match", "styling_contrast", "styling_partial_tuck",
               "styling_tuck", "styling_tuck_like", "styling_asymmetry", "surfaces_family_echo",
               "surfaces_contrast", "surfaces_continuation"}
OBJECTS = {"garments_identity", "garments_independence", "component_material",
           "garments_container", "garments_carried_role", "garments_bag_dimension",
           "styling_capability", "family_membership"}
OWNERS = {"physical_item", "visible_form", "component", "layer", "region"}
# Values on these propositions refine a positive. For example, both shared
# and sole suspension answer the shoulder-load question affirmatively.
PRESENCE = {"toe_exposure", "toe_division", "bag_support", "component_material", "form_presence",
            "family_membership", "garments_independence", "garments_container", "garments_assembly",
            "garments_side_presence", "styling_scrunching", "styling_partial_tuck", "styling_tuck",
            "styling_contact", "styling_color_match", "styling_contrast", "styling_asymmetry"}
EXCLUSIVE = {"garments_shoulder_coverage", "garments_bag_scale", "garments_toe_outline"}
REQUIRE_QUALIFIER = {"form_presence", "component_material", "garments_side_presence", "interaction",
                     "styling_color_match", "styling_contrast", "styling_asymmetry"}


def _grain(feature, entities):
    if feature in WEARER_SIDE:
        return "wearer_side"
    if feature in PART_SIDE:
        return "participant_side"
    if feature in BAGS:
        return "bag_in_state"
    if feature == "styling_orientation":
        return "entity_in_state"
    if feature in GROUPS:
        return "assembly" if feature == "garments_assembly" else "group"
    if entities == ["relationship"]:
        return "pair" if feature in FIELD_PAIRS else "interface"
    if feature == "form_presence":
        return "appearance"
    if feature in OBJECTS:
        return "entity"
    if feature in DIGIT:
        return "digit"
    return "regional"


def _shipped(rule):
    name = rule["feature_id"]
    if name in DEFINITIONS:
        return rule["definition"] == DEFINITIONS[name]
    domain = feature_spec(name).domain
    return (bool(domain)
            and rule["definition"] == import_module(".." + domain, __package__).FEATURES.get(name))


def counting_policy(rule, unit="target", *, value=None, qualifier=""):
    """Return a JSON-compatible description of one frozen denominator and test.

    value selects a variant, independently of the observation stream's
    qualifier. Unsupported comparisons still retain the recorded descriptions.
    """
    feature, definition = rule["feature_id"], rule["definition"]
    kind = value_kind(feature)
    grain = _grain(feature, definition["entities"])
    if unit not in ("target", "appearance", "pair", "side", "assembly", *OWNERS):
        raise ValueError("Unknown counting unit")
    if ((unit == "side" and grain not in ("wearer_side", "participant_side"))
            or (unit == "pair" and grain not in ("pair", "interface"))
            or (unit == "assembly" and grain != "assembly")
            or (unit in OWNERS and grain in ("pair", "interface", "group", "assembly", "wearer_side"))):
        raise ValueError("Counting unit incompatible with the question")
    if unit == "appearance":
        if feature in BILATERAL:
            rollup = "both_sides"
        elif (feature in PRESENCE or feature == "garments_identity" or feature in BAGS
              or feature.startswith(("surfaces_", "styling_")) or "appearance" in definition["entities"]
              or grain in ("interface", "pair", "group")):
            rollup = "any_in_appearance"
        else:
            raise ValueError("This feature has no implemented appearance rollup")
    elif unit in OWNERS:
        rollup = "any_on_owner"
    elif grain == "appearance":
        rollup = "any_in_appearance"
    else:
        rollup = "direct"

    spec = feature_spec(feature)
    variants = spec.terms if feature == "garments_independence" else definition["variants"]
    if spec.qualifier_role == "target" and qualifier and qualifier in variants:
        if value is not None and value != qualifier:
            raise ValueError("The counting value contradicts the qualified target")
        value = qualifier
    test, withheld = "presence", None
    if value is not None:
        text(value)
        if not variants or value not in variants:
            raise ValueError("Select a supported variant of this recording question")
        if feature == "garments_identity":
            identity_path(value)
            test = "identity_path"
        elif feature in EXCLUSIVE:
            test = "exclusive_value"
        elif feature.startswith("garments_") or feature in ("toe_exposure", "toe_division"):
            test = "exact_positive"
        else:
            withheld = "No value comparison is defined for this question."
    elif (feature in {"geometry_proportion", "geometry_component_relation"}
          or (feature not in PRESENCE and kind not in ("binary", "relationship"))):
        withheld = "This description needs a supported value-specific counting rule."
    if spec.domain == "surfaces" and spec.qualifier_role == "target" and not qualifier:
        withheld = "A source claim needs a named proposition before estimating prevalence."
    if kind in ("numeric", "multilabel", "transformation", "unknown"):
        withheld = "No prevalence test for " + kind + " answers."
    if rule["methodology"] != EDITION or rule["previous"] is not None or not _shipped(rule):
        if unit != "target":
            raise ValueError("Reconcile the revised rule before using this rollup")
        withheld = "Reconcile this recording definition with the counting policy."
    denominator = definition["denominator"]
    if unit == "appearance":
        denominator = "Registered appearances, once per look, retaining missing and hidden opportunities."
    elif unit in OWNERS:
        denominator = "Distinct eligible " + unit.replace("_", " ") + " anchors on the declared roster."
    return dict(opportunity=grain, rollup=rollup, value_kind=kind, test=test, value=value,
                withheld_reason=withheld, denominator=denominator, target_denominator=definition["denominator"],
                negative_rule={"direct": "Exhaustive exclusion of the scoped proposition.",
                               "both_sides": "Exclusion on both wearer sides in one configuration.",
                               "any_in_appearance": "Direct whole-appearance exclusion only.",
                               "any_on_owner": "Direct whole-owner exclusion only."}[rollup])


def opportunity_key(policy, slot):
    """One local question, before any broader existential rollup."""
    grain = policy["opportunity"]
    look, state, side = slot["appearance_id"], slot["state_id"], slot["side"]
    entity = slot["entity_id"]
    if grain == "appearance" and policy["rollup"] != "any_on_owner":
        return dump([look])
    if grain == "wearer_side":
        return dump([look, state, side])
    if entity is None:
        # An unmapped target is a coverage gap, never evidence for an item.
        return None
    if slot["entity_kind"] == "relationship":
        parts = [slot["predicate"], sorted(slot["participants"])]
        if grain == "interface":
            parts += [slot["region"], side]
    elif grain in ("digit", "participant_side"):
        parts = [entity, side]
    elif grain == "bag_in_state":
        parts = [slot["bag_id"]]
    elif grain == "entity":
        # A primary identity or component claim still concerns the same
        # object when observed during a turn.
        return dump([look, entity])
    elif grain == "entity_in_state":
        parts = [entity]
    else:
        parts = [entity, slot["region"], side]
    return dump([look, state, *parts])


def validate_units(roster, slots):
    """Repeat structural checks when consuming frozen slots, including subsets."""
    feature, policy = roster["feature_id"], roster["policy"]
    grain = policy["opportunity"]
    seen, questions, states, scoped = {}, set(), {}, {}
    for slot in slots:
        side, entity = slot["side"], slot["entity_id"]
        if slot["target_id"] is None and entity is None and policy["rollup"] == "any_in_appearance":
            continue
        if feature in WEARER_SIDE | PART_SIDE | DIGIT and side not in SIDES:
            raise ValueError("A side-specific opportunity needs left or right")
        if feature == "styling_asymmetry" and side != "both":
            raise ValueError("Asymmetry needs both sides")
        if entity is not None:
            question = (entity, slot["region"], side, slot["state_id"])
            if question in questions:
                raise ValueError("One scoped adjudication cannot supply multiple opportunities")
            questions.add(question)
            if slot["entity_kind"] == "relationship":
                people = slot["participants"]
                if (len(people) < 2 or len(people) != len(set(people))
                        or (slot["predicate"] not in GROUPS and len(people) != 2)):
                    raise ValueError("Expected distinct participants and exactly two for a pair")
                if feature not in ("family_membership", slot["predicate"]):
                    raise ValueError("Mismatched relationship predicate")
        key = opportunity_key(policy, slot)
        if key != slot["opportunity_key"]:
            raise ValueError("Mismatched semantic opportunity")
        if key is None:
            continue
        # An unspecified state could coincide with a named state. Only
        # explicitly separate configurations create separate opportunities.
        base = opportunity_key(policy, dict(slot, state_id=None))
        pinned = slot["state_id"] is not None
        if scoped.setdefault(base, pinned) != pinned:
            raise ValueError("Reconcile named and unspecified configurations of the same unit")
        if key in seen:
            if slot.get("participants"):
                raise ValueError("Count a pair or assembly and its inverse once")
            if grain == "wearer_side":
                raise ValueError("Duplicate opportunity for this wearer side")
            if grain != "appearance" and slot["eligibility"] != seen[key]["eligibility"]:
                raise ValueError("Reconcile eligibility for the same opportunity")
        seen[key] = slot
        if roster["unit"] in OWNERS:
            owner = slot["owner_id"]
            declaration = (slot["state_id"], slot["eligibility"], slot.get("independence_revision"))
            if states.setdefault(owner, declaration) != declaration:
                raise ValueError("Keep owner configurations and eligibility consistent")


def classify(policy, row):
    """Project a scoped D38 answer onto the specified trait, never onto its inverse by default."""
    status, value = row["status"], row.get("value")
    if status not in ("present", "absent"):
        return status
    if policy["withheld_reason"]:
        return "indeterminate"
    wanted, test = policy["value"], policy["test"]
    if test == "presence":
        return status
    if status == "absent":
        # Excluding an opening excludes every type of opening. An absent
        # answer to an unqualified description cannot exclude a named value.
        if row["qualifier"] == wanted or (row["feature_id"] in PRESENCE and not row["qualifier"]):
            return "absent"
        return "indeterminate"
    if not value:
        return "indeterminate"
    if test == "identity_path":
        try:
            path = identity_path(value)
        except ValueError:
            return "indeterminate"
        return "present" if wanted in path else "indeterminate"
    if value == wanted:
        return "present"
    if (test == "exclusive_value" and value in feature_spec(row["feature_id"]).terms
            and not row.get("alternatives") and not row.get("missing")):
        return "absent"
    # A different label need not rule out coexistence, a narrower identity
    # or a compatible mechanism on another part of the same object.
    return "indeterminate"
