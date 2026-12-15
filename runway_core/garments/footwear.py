"""D19–D22. Evaluate each footwear side separately, even within one pair."""

from .core import Check, ITEM, SHOE, absent, definition, present, starter, uncertain


OPENINGS = {"peep": "Peep aperture", "partial": "Partial opening", "open": "Fully open front",
            "opening": "Toe opening"}
DIVISIONS = {"big_toe": "Separate big-toe compartment", "individual": "Individually divided toes"}
CONTOURS = {"broad_arc": "Round", "long_curve": "Oval", "soft_taper": "Almond",
            "sharp_tip": "Pointed", "flat_front": "Square", "sloping_front": "Oblique",
            "follows_toes": "Anatomical"}

# Deliberately allow the same inspected toe packet for the three questions.
# 'at_edge' names what the traced opening reveals or what covers it.
TOE = dict(front=(*OPENINGS, "closed", "unknown"), edge_traced=bool,
           at_edge=("skin", "hosiery", "transparent_upper", "dark_interior", "opaque_upper", "unknown"),
           enclosure_inspected=bool, compartments=(*DIVISIONS, "undivided", "unknown"),
           boundaries_traced=bool, all_boundaries_checked=bool,
           mark=("seam", "groove", "paint", "post", "notch", "split_label"),
           contour=tuple(CONTOURS), complete_outline=bool, perspective_checked=bool)


def exposure(rule, data, basis):
    front, edge = data.get("front"), data.get("at_edge")
    if front in OPENINGS and data.get("edge_traced") and edge in ("skin", "hosiery"):
        return present(OPENINGS[front], f"The traced shoe opening exposes {edge} at the toe.")
    if front == "closed" and data.get("edge_traced") and data.get("enclosure_inspected"):
        if edge in ("skin", "hosiery", "dark_interior", "unknown"):
            return uncertain(rule, "Resolve the apparent gap against the complete front enclosure.")
        layer = "transparent " if edge == "transparent_upper" else ""
        return absent(f"The entire {layer}toe enclosure was inspected and traced closed.",
                      "The shoe covers the toe area without an opening.")
    if edge == "transparent_upper":
        return uncertain(rule, "Trace the complete enclosure or a real break in its edge.",
                         "Seeing through an upper does not establish a toe opening.")
    if edge == "dark_interior":
        return uncertain(rule, "Seek a lit oblique view of the toe edge.",
                         "The dark interior could mask an opening.")
    return uncertain(rule, "Trace the aperture against skin or hosiery or inspect the entire enclosure.",
                     "A notch, division or incomplete edge cannot settle exposure.")


def division(rule, data, basis):
    kind = data.get("compartments")
    if data.get("boundaries_traced"):
        if kind in DIVISIONS:
            return present(DIVISIONS[kind], "Distinct compartment boundaries separate the toes.")
        if kind == "undivided" and data.get("all_boundaries_checked"):
            return absent("All relevant toe boundaries traced as one compartment.",
                          "The inspected toe is undivided.")
    return uncertain(rule, "Trace structural compartment edges in a matched toe detail.")


def outline(rule, data, basis):
    if data.get("contour") and data.get("complete_outline") and data.get("perspective_checked"):
        return present(CONTOURS[data["contour"]], "Complete toe contour checked for perspective.")
    return uncertain(rule)


def shaft(rule, data, basis):
    if data.get("join") == "separate":
        return uncertain(rule, "Locate the footwear upper beneath the separate covering.",
                         "The separate covering cannot establish shaft extent.")
    if data.get("join") != "continuous":
        return uncertain(rule, "Trace the join from the foot onto the leg.",
                         "A gaiter, sock or trouser panel may supply the apparent shaft.")
    level = data.get("landmark")
    if level and data.get("edge") == "visible":
        return present(level, "The connected shaft ends at the visible landmark.")
    if level and data.get("edge") == "hidden":
        return present("at least " + level, "Only the minimum visible extent is established.",
                       uncertainty="Upper edge hidden. Exclude from exact endpoint comparisons.",
                       missing="A view of the shaft top beyond the obstruction.")
    return uncertain(rule)


LEVELS = ("below ankle", "ankle", "above ankle", "lower calf", "midcalf", "upper calf",
          "knee", "above knee", "thigh", "hip")
CHECKS = {
    "toe_exposure": starter("toe_exposure", TOE, exposure),
    "toe_division": starter("toe_division", TOE, division),
    "garments_toe_outline": Check(
        definition("Toe outline", "Footwear geometry", "Which contour describes the full toe?",
                   "D20 D28 D33", SHOE, "Inspect the complete outline and check perspective.",
                   ["Foreshortening", "Hidden edge"], "Preserve the visible contour segment.",
                   variants=CONTOURS.values(), entities=ITEM + ("region",)),
        TOE, outline),
    "garments_shaft_extent": Check(
        definition("Shaft extent", "Boot shaft", "How far can the connected shaft be traced?",
                   "D22 D28", SHOE, "Trace the foot junction and identify a visible leg landmark.",
                   ["Separate leg covering", "Concealed continuation"], "Keep the visible leg covering.",
                   variants=LEVELS, exclusions=["Treating the skirt hem as the shaft top"]),
        dict(join=("continuous", "hidden", "separate"), landmark=LEVELS, edge=("visible", "hidden")),
        shaft),
}
