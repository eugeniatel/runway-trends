"""D23–D26. Position, available hardware and active load are distinct."""

from decimal import Decimal, InvalidOperation

from .core import BAG, Check, absent, definition, present, starter, uncertain

MECHANISMS = ("single handle", "paired handles", "cut-out", "short strap", "long strap",
              "chain", "wrist loop", "finger ring", "belt loop", "clip", "strap", "handle")
PLACEMENTS = ("underarm", "torso", "waist", "hip", "back", "beside hand", "thigh", "knee", "lower leg")
OTHER = ["handle in hand", "direct grip", "underarm pressure", "elbow", "forearm", "wrist",
         "finger", "waist", "back", "another object"]
SCALES = {"jewelry-like": ("micro", "jewelry"), "hand-scale": ("mini", "hand"),
          "fits beneath forearm": ("small", "forearm"), "intermediate": ("medium", "torso"),
          "substantial": ("large", "torso"), "dominant": ("oversized", "silhouette")}
CARRY = dict(placement=PLACEMENTS, body_located=bool, mechanism=MECHANISMS, anchors_traced=bool,
             route=("to_shoulder", "diagonal_to_shoulder", "hanging", "off_shoulders", "partial"),
             load=("taut_suspension", "suspended_in_motion", "contact_only", "slack"),
             other_supports=OTHER, other_load_traced=bool,
             both_shoulders_checked=bool, all_routes_checked=bool)


def shoulder(rule, data, basis):
    route, load = data.get("route"), data.get("load")
    elsewhere = data.get("other_supports") and data.get("other_load_traced")
    if route in ("to_shoulder", "diagonal_to_shoulder") and data.get("anchors_traced"):
        if load in ("taut_suspension", "suspended_in_motion"):
            value = "Shared support" if elsewhere else "Shoulder support"
            return present(value, "Suspension is traceable from the bag anchors to the shoulder.")
    if (route in ("hanging", "off_shoulders") and data.get("both_shoulders_checked")
            and data.get("all_routes_checked") and elsewhere
            and load not in ("taut_suspension", "suspended_in_motion")):
        return absent("All routes and both shoulders checked. Load traced elsewhere only.",
                      "Support through " + ", ".join(data["other_supports"]) + " excludes shoulder load.")
    return uncertain(rule, "Trace the complete load path to the shoulder or verify exclusive support elsewhere.",
                     "Position, contact or an available strap cannot settle shoulder load.")


def placement(rule, data, basis):
    if data.get("placement") and data.get("body_located"):
        return present(data["placement"], "Bag body located against the wearer.")
    return uncertain(rule)


def mechanism(rule, data, basis):
    if data.get("mechanism") and data.get("anchors_traced"):
        return present(data["mechanism"], "Attachment points traced back to the bag.")
    return uncertain(rule)


def other_load(rule, data, basis):
    if data.get("other_supports") and data.get("other_load_traced"):
        return present(", ".join(sorted(data["other_supports"])), "Load traced at the stated contacts.")
    return uncertain(rule)


def scale(rule, data, basis):
    if (data.get("comparison") and data.get("reference") and data.get("similar_plane")
            and data.get("edges_visible") and data.get("distortion_excluded")):
        label, reference = SCALES[data["comparison"]]
        if data["reference"] != reference:
            return uncertain(rule, "Compare with the relevant reference, " + reference + ".")
        return present(label, f"Visible extent judged {data['comparison']} against {reference}.",
                       uncertainty="Qualitative comparison only. Size boundaries are uncalibrated.")
    return uncertain(rule)


def dimensions(rule, data, basis):
    if "stated_measure" in data:
        try:
            measure = Decimal(data["stated_measure"])
        except InvalidOperation as exc:
            raise ValueError("Supply one numeric dimension as stated") from exc
        if not measure.is_finite() or measure <= 0:
            raise ValueError("Expected a finite positive measure")
    if (data.get("variant_matched") and data.get("stated_measure") and data.get("units")
            and data.get("dimension") and data.get("source_scope") == "entity"):
        return present(f"{data['dimension']} {data['stated_measure']} {data['units']}",
                       "Attributed dimension with units for the matched variant.")
    return uncertain(rule)


CHECKS = {
    "bag_support": starter("bag_support", CARRY, shoulder),
    "garments_bag_placement": Check(
        definition("Bag placement", "Bag carrying", "Where does the container body sit?",
                   "D24 D143", BAG, "Locate the body relative to a visible wearer landmark.",
                   ["Handle position", "Projected strap position"], "Retain the visible segment.",
                   entities=("physical_item", "visible_form"), variants=PLACEMENTS),
        CARRY, placement),
    "garments_bag_mechanism": Check(
        definition("Carrying mechanism", "Bag carrying", "Which carrying mechanism is attached?",
                   "D24 D26", "One mechanism on a bag", "Follow the mechanism to its anchors.",
                   ["Loose strap", "Decorative trim"], "Keep the hardware visible at this location.",
                   variants=MECHANISMS, combinations=["Unused", "Shared support"]),
        CARRY, mechanism),
    "garments_bag_other_load": Check(
        definition("Other support", "Bag carrying", "Which other contacts bear weight?",
                   "D24 D143", BAG, "Follow the load to each supporting contact.",
                   ["Stabilizing touch", "Proximity"], "Keep position and visible contact.",
                   entities=("physical_item", "visible_form"), variants=OTHER),
        CARRY, other_load),
    "garments_bag_scale": Check(
        definition("Relative bag scale", "Bag size", "How does the body compare with a visible reference?",
                   "D25", BAG, "Check complete edges in a similar plane without compression or foreshortening.",
                   ["Distance to hip", "Compressed grip"], "Keep the observable dimension and its limits.",
                   variants=[v[0] for v in SCALES.values()],
                   exclusions=["Centimeters inferred from wearer", "Commercial size"]),
        dict(reference=("jewelry", "hand", "torso", "forearm", "silhouette"),
             comparison=tuple(SCALES), similar_plane=bool,
             edges_visible=bool, distortion_excluded=bool), scale),
    "garments_bag_dimension": Check(
        definition("Reported bag dimension", "Bag size", "What measure and units does the source give?",
                   "D23 D25", "One dimension of a matched bag variant",
                   "Match the variant and cite the stated dimension, measure and unit.",
                   ["Related variant", "Commercial size name"], "Keep the original claim at its source scope.",
                   bases=("claim",), entities=("physical_item", "visible_form")),
        dict(variant_matched=bool, source_scope=("entity", "collection", "line"), stated_measure=str,
             units=str, dimension=("width", "height", "depth", "handle drop", "strap length", "capacity")),
        dimensions),
}
