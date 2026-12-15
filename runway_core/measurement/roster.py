"""Declare the population and its exact Phase 3 questions independently of trait answers."""

from .. import observations as obs
from ..observations.definitions import DEFINITIONS
from ..observations.storage import atomic, dump, one, rows, text, token
from ..observations.support import check_question
from .storage import append
from .units import (BILATERAL, OWNERS, REQUIRE_QUALIFIER, SIDES, counting_policy,
                    opportunity_key, validate_units)

BINDING_FIELDS = {"target_id", "appearance_id", "region", "side", "entity_id", "state_id",
                  "independence_revision"}


def current_reviews(db, event_id, question):
    """Only identifiers and origins for the exact scoped question, never blind answers."""
    records = db.execute("""SELECT revision_id,origin FROM obs_current_readings
        WHERE event_id=? AND stage IN ('assisted','blind') AND appearance_id=? AND entity_id=?
          AND feature_id=? AND region=? AND side=? AND state_id IS ? AND family_id IS ?
          AND qualifier=? AND basis=?""",
        (event_id, question["appearance_id"], question["entity_id"], question["feature_id"],
         question["region"], question["side"], question["state_id"], question["family_id"],
         question["qualifier"], question["basis"]))
    return {pin: origin for pin, origin in records if obs.detail(db, event_id, pin)["current"]}


def review_gap(pins, reviews):
    """Use the same review requirements for eligibility and classification as inspection."""
    if not pins:
        return "missing_review"
    if any(reviews[pin] != "human" for pin in pins if pin in reviews):
        return "unsupported_origin"
    if set(pins) != reviews.keys():
        return "outstanding_review"
    return None


def _population(db, event_id, feature):
    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", (event_id,), "Unknown event")
    looks = rows(db, """SELECT * FROM evidence_appearances WHERE event_id=?
                        ORDER BY appearance_id""", (event_id,))
    targets = rows(db, """SELECT * FROM evidence_targets WHERE event_id=? AND feature=?
                          ORDER BY target_id""", (event_id, feature))
    states = rows(db, """SELECT * FROM evidence_states WHERE event_id=?
                         ORDER BY appearance_id,state_id""", (event_id,))
    return dict(event=event, appearances=looks, targets=targets, states=states)


def roster_changes(db, event_id, roster):
    changes = []
    feature = roster["feature_id"]
    rule = obs.rule(db, feature)
    if rule["rule_revision"] != roster["rule_revision"]:
        changes.append("rule")
    if _population(db, event_id, feature) != roster["population"]:
        changes.append("population")
    if changes:
        return changes
    # Reconstruct against the registered endpoints and ownership chain. Old
    # rosters without semantic keys need a new freeze, never an in-place fix.
    if "policy" not in roster:
        return ["counting_policy"]
    try:
        policy = counting_policy(rule, roster["unit"], value=roster["value"], qualifier=roster["qualifier"])
        if policy != roster["policy"]:
            return ["counting_policy"]
        bindings = [{k: s[k] for k in BINDING_FIELDS if s.get(k) is not None}
                    for s in roster["slots"] if s["entity_id"] is not None]
        if _bind(db, event_id, roster, rule["definition"], bindings) != roster["slots"]:
            changes.append("bindings")
    except ValueError:
        changes.append("bindings")
    return changes


def _slots(population, feature_id, unit):
    """Never infer a shoe, symmetry or an appearance from a photograph."""
    targets = []
    bilateral = unit == "appearance" and feature_id in BILATERAL
    indexed = {}
    for target in population["targets"]:
        look, side = target["appearance_id"], target["side"]
        text(look, side, target["target_id"], target["region"], target["unit"],
             target["basis"], target["requirement"])
        if side not in (*SIDES, "central", "both", "unspecified"):
            raise ValueError("Use Phase 3 side names")
        if bilateral and side not in SIDES:
            raise ValueError("A side-specific opportunity needs left or right")
        if bilateral and (look, side) in indexed:
            raise ValueError("Duplicate opportunity at the requested counting unit")
        slot = dict(target_id=target["target_id"], appearance_id=look, side=side,
                    region=target["region"], eligibility=target["eligibility"])
        targets.append(slot)
        indexed[look, side] = slot
    if unit != "appearance":
        return targets
    looks = [r["appearance_id"] for r in population["appearances"]]
    if bilateral:
        return [indexed.get((look, side), dict(target_id=None, appearance_id=look, side=side,
                        region=BILATERAL[feature_id], eligibility="eligible"))
                for look in looks for side in SIDES]
    registered = {s["appearance_id"] for s in targets}
    return targets + [dict(target_id=None, appearance_id=look, side="unspecified",
                           region="whole", eligibility="eligible") for look in looks if look not in registered]


def _owner(db, event_id, slot, entity, binding, roster):
    """Follow established links only. Physical anchors alone are insufficient."""
    unit, feature = roster["unit"], roster["feature_id"]
    if roster["policy"]["opportunity"] == "bag_in_state" or unit in OWNERS:
        ancestors = {}
        node = entity
        while True:
            ancestors.setdefault(node["kind"], node["entity_id"])
            if node["parent_id"] is None:
                break
            node = obs.entity(db, event_id, node["parent_id"])
        if roster["policy"]["opportunity"] == "bag_in_state":
            slot["bag_id"] = ancestors.get("physical_item") or ancestors.get("visible_form")
            if not slot["bag_id"]:
                raise ValueError("Bind a bag appearance or a component with a known bag owner")
        if unit in OWNERS:
            if unit not in ancestors:
                raise ValueError("No registered owner at this counting unit")
            slot["owner_id"] = ancestors[unit]
    physical = unit == "physical_item" or (unit == "appearance" and feature == "garments_identity")
    if "independence_revision" in binding:
        pin = binding["independence_revision"]
        token(pin)
        item = obs.detail(db, event_id, pin)
        if (not physical or not item["current"] or item["kind"] != "observation"
                or item["feature_id"] != "garments_independence" or item["status"] != "present"
                or item["origin"] != "human" or item["stage"] != "adjudication"
                or counting_policy(item["rule"])["withheld_reason"]
                or item["state_id"] != slot["state_id"] or item["basis"] != "visual"
                or item["entity_id"] != slot.get("owner_id", entity["entity_id"])):
            raise ValueError("Expected a current human independence adjudication for this physical item")
        reviews = [d["input_id"] for d in item["dependencies"] if d["role"] == "review"]
        if review_gap(reviews, current_reviews(db, event_id, item)):
            raise ValueError("Reconcile the current human reviews of physical item independence")
        slot["independence_revision"] = pin
    elif physical and slot["eligibility"] == "eligible":
        raise ValueError("Physical item eligibility requires an independence_revision")


def _bind(db, event_id, roster, definition, bindings):
    feature_id, unit, population = roster["feature_id"], roster["unit"], roster["population"]
    slots = _slots(population, feature_id, unit)
    by_target = {s["target_id"]: s for s in slots if s["target_id"] is not None}
    virtual = {(s["appearance_id"], s["side"]): s for s in slots if s["target_id"] is None}
    states = {(r["appearance_id"], r["state_id"]) for r in population["states"]}
    configurations = {}
    for binding in bindings:
        if not isinstance(binding, dict) or set(binding) - BINDING_FIELDS:
            raise ValueError("Unexpected target mapping fields")
        entity_id, state = binding.get("entity_id"), binding.get("state_id")
        text(entity_id)
        if "target_id" in binding:
            text(binding["target_id"])
            slot = by_target.get(binding["target_id"])
        else:
            text(binding.get("appearance_id"), binding.get("side", "unspecified"))
            slot = virtual.get((binding["appearance_id"], binding.get("side", "unspecified")))
        if not slot or "entity_id" in slot:
            raise ValueError("Missing, out-of-scope or duplicate target mapping")
        if any(key in binding and binding[key] != slot[key] for key in ("appearance_id", "region", "side")):
            raise ValueError("Mapping disagrees with the target's appearance, region or side")
        look = slot["appearance_id"]
        entity = obs.entity(db, event_id, entity_id)
        if entity["appearance_id"] != look or entity["kind"] not in definition["entities"]:
            raise ValueError("Wrong appearance or entity kind for target")
        if slot["target_id"] is None and feature_id not in BILATERAL and entity["kind"] != "appearance":
            raise ValueError("An appearance claim needs the whole appearance as its subject")
        if state is not None:
            text(state)
            if (look, state) not in states:
                raise ValueError("Unknown state on this appearance")
        if roster["policy"]["rollup"] == "both_sides" and configurations.setdefault(look, state) != state:
            raise ValueError("Keep footwear and other bilateral configurations separate")
        participants = [m["entity_id"] for m in check_question(
            db, event_id, entity, feature_id, definition, slot["region"], slot["side"], roster["basis"])]
        if participants:
            slot["predicate"] = entity["label"]
        slot.update(entity_id=entity_id, state_id=state, subject_id=entity["subject_id"],
                    entity_kind=entity["kind"], participants=participants)
        _owner(db, event_id, slot, entity, binding, roster)
    for slot in slots:
        slot.setdefault("entity_id", None)
        slot.setdefault("state_id", configurations.get(slot["appearance_id"]))
        # Disjoint namespaces, even for IDs with punctuation or Unicode.
        slot["slot_id"] = (dump(["target", slot["target_id"]]) if slot["target_id"] is not None
                           else dump(["unregistered", slot["appearance_id"], slot["side"]]))
        slot["opportunity_key"] = opportunity_key(roster["policy"], slot)
    validate_units(roster, slots)
    return slots


@atomic
def freeze_roster(db, event_id, roster_id, *, feature_id, rule_revision, scope, level,
                  author, reason, bindings=(), unit="target", basis="visual", qualifier="",
                  family_id=None, previous=None, value=None):
    """Freeze a versioned roster of all event targets for one exact feature.

    Bindings are a list of {target_id, entity_id, state_id?}. Region, side and
    appearance come from the target. Specify any of them to cross-check.
    A missing binding leaves a gap. A target's unit describes its opportunity,
    not an inferred entity ID. One qualifier, basis and family per roster.

    unit='target' counts scoped opportunities, consolidating evidence for
    the same bag or component. 'side', 'pair' and 'assembly' enforce those
    specific grains. For an explicit variant use value, e.g. 'full' shoulder
    coverage. qualifier selects the exact observation stream. For rules
    with a named target variant that qualifier also fixes the value.

    unit='appearance' includes all registered looks. Bilateral questions
    create a slot per wearer side, even without a target. Bind such a slot
    with {appearance_id, side, entity_id, state_id?}. A whole appearance uses
    region 'whole', side 'unspecified'. A local negative never excludes the
    trait throughout the look.

    For component, visible_form, layer, region and physical_item units, bind
    registered owners or their descendants. For physical items (also primary
    identity by look) pin independence_revision on each eligible binding.
    Unknown eligibility requires explicit joint scenarios at calculation.
    """
    text(event_id, roster_id, feature_id, scope, level, basis)
    token(rule_revision)
    if not isinstance(unit, str) or not isinstance(bindings, (list, tuple)):
        raise ValueError("Expected a unit and a list of bindings")
    rule = obs.rule(db, feature_id)
    definition = rule["definition"]
    if rule_revision != rule["rule_revision"]:
        raise ValueError("Stale or mismatched rule revision")
    if basis not in definition["bases"]:
        raise ValueError("Incompatible evidence basis")
    if feature_id in REQUIRE_QUALIFIER and not qualifier:
        raise ValueError(f"Specify the qualifier for {feature_id}")
    if qualifier != "":
        text(qualifier)
    if (feature_id == "family_membership") != (family_id is not None):
        raise ValueError("Pin a family only for family membership")
    if family_id is not None:
        text(family_id)
        one(db, "SELECT 1 FROM obs_families WHERE event_id=? AND family_id=?",
            (event_id, family_id), "Unknown family")
    if unit == "appearance" and feature_id == "toe_exposure" and definition != DEFINITIONS[feature_id]:
        raise ValueError("Reconcile the revised footwear rule before using this rollup")
    policy = counting_policy(rule, unit, value=value, qualifier=qualifier)
    population = _population(db, event_id, feature_id)
    payload = dict(feature_id=feature_id, rule_revision=rule_revision, methodology=rule["methodology"],
                   question=definition["question"], scope=scope, level=level, basis=basis,
                   qualifier=qualifier, family_id=family_id, unit=unit, target_unit=definition["unit"],
                   population=population, value=policy["value"], policy=policy)
    payload["slots"] = _bind(db, event_id, payload, definition, bindings)
    if feature_id == "toe_exposure" and unit == "appearance":
        payload["question"] = "Does this appearance show open-toe footwear?"
    return append(db, event_id, "roster", roster_id, previous, None, author, reason, payload)
