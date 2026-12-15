"""D50, D55–D58, D72. Calculations on supplied visible paths in a single rendering.

Coordinates are edge coordinates in the original image, x right, y down,
including for mirrored images. 'side' always denotes the wearer's side.
The crop is [left, top, right, bottom] in those coordinates. Store the resize
history but undo it before supplying marks. Each mark is an identified edge
or landmark on one layer in that same projection. Alternative placements
replace points by role *jointly*, so a shared uncertain reference can move
with its numerator. Ranges cover only the specified scenarios.

Invalidity returns reasons and inputs, never a made-up zero. Malformed
schemas raise ValueError. On success payload is suitable for obs.derive
(kind='measurement') with supporting Phase 3 observations pinned by caller.
"""

import math
from copy import deepcopy

from ..observations.storage import text, token

SIDES = {"left", "right", "both", "central", "unspecified"}
VIEWS = {"front", "back", "left_profile", "right_profile", "oblique", "unknown"}
LIMITS = {"occluded", "partial", "inferred", "out_of_frame", "insufficient_resolution",
          "motion_obscured", "lighting_obscured", "conflicting", "unexamined", "unmatched"}
SCALES = {"styled", "clothing", "garment", "component", "region"}
_SCOPE_TEXT = ("event_id appearance_id subject_id entity_id layer region side state_id "
               "phase source_id view_id frame camera_id orientation scale axes unit "
               "resize uncertainty").split()
_SCOPE_FLAGS = ("camera_checked", "pose_checked", "depth_compatible", "mirrored")


def fields(obj, required, optional=()):
    if not isinstance(obj, dict) or not set(required) <= obj.keys() <= set(required) | set(optional):
        raise ValueError("Expected fields " + ", ".join(sorted(required)))


def number(value, *, positive=False):
    if (type(value) not in (float, int) or abs(value) > 1.7976931348623157e308
            or not math.isfinite(value) or (positive and value <= 0)):
        raise ValueError("Expected a finite number" + (" above zero" if positive else ""))
    return value


def flag(value):
    if type(value) is not bool:
        raise ValueError("Expected a boolean")
    return value


def choice(value, choices):
    text(value)
    if value not in choices:
        raise ValueError("Expected one of " + ", ".join(sorted(choices)))
    return value


def vector(values, size):
    if not isinstance(values, list) or len(values) != size:
        raise ValueError(f"Expected {size} coordinates")
    return [number(v) for v in values]


def check_scope(scope, *, plane="projected", depth=True):
    fields(scope, _SCOPE_TEXT + list(_SCOPE_FLAGS) + ["match_revision", "resolution", "crop"])
    text(*(scope[k] for k in _SCOPE_TEXT))
    token(scope["match_revision"])
    choice(scope["side"], SIDES)
    choice(scope["scale"], SCALES)
    orientation = choice(scope["orientation"], VIEWS)
    choice(scope["unit"], {"original_px"})
    choice(scope["axes"], {"x_right_y_down"})
    w, h = vector(scope["resolution"], 2)
    x0, y0, x1, y1 = vector(scope["crop"], 4)
    if type(w) is not int or type(h) is not int or not (0 <= x0 < x1 <= w and 0 <= y0 < y1 <= h):
        raise ValueError("Invalid original resolution or crop bounds")
    for k in _SCOPE_FLAGS:
        flag(scope[k])
    errors = []
    if not scope["camera_checked"]:
        errors.append("camera motion, lens, pitch or rotation unresolved")
    if not scope["pose_checked"]:
        errors.append("pose or foreshortening unresolved")
    if depth and not scope["depth_compatible"]:
        errors.append("reference depth incompatible or unknown")
    if orientation == "unknown":
        errors.append("orientation unknown")
    if plane == "frontal" and orientation not in {"front", "back"}:
        errors.append("frontal or rear projection required")
    if plane == "profile" and orientation not in {"left_profile", "right_profile"}:
        errors.append("profile projection required")
    return errors


def inside(scope, point):
    x, y = vector(point, 2)
    x0, y0, x1, y1 = scope["crop"]
    return x0 <= x <= x1 and y0 <= y <= y1


def invalid(reasons, **raw):
    return dict(valid=False, reasons=list(dict.fromkeys(reasons)), inputs=deepcopy(raw))


def measured(value, unit, calculation, denominator, uncertainty, **raw):
    text(unit, calculation, denominator, uncertainty)
    return dict(valid=True, reasons=[], payload=dict(
        value=number(value), unit=unit, calculation=calculation, denominator=denominator,
        uncertainty=uncertainty, **deepcopy(raw)))


def ease(garment, reference, *, unit, level, size, closure, tension, method,
         posture, comparator, matched_paths, uncertainty):
    """Finished circumference minus the wearer or specification at that level.

    Use documented circumferences in the same units. A flat width or image
    span is never an admissible measurement method for this calculation.
    """
    choice(unit, {"mm", "cm", "in"})
    choice(comparator, {"wearer", "size_specification"})
    choice(tension, {"relaxed", "tensioned"})
    text(level, size, closure, method, posture, uncertainty)
    raw = dict(garment=garment, reference=reference, unit=unit, level=level, size=size,
               closure=closure, tension=tension, method=method, posture=posture,
               comparator=comparator, matched_paths=flag(matched_paths))
    if garment is None or reference is None or not matched_paths:
        return invalid(["matched circumferences required"], measurements=raw)
    difference = number(garment, positive=True) - number(reference, positive=True)
    return measured(difference, unit, "finished circumference minus reference circumference",
                    f"one matched {comparator} circumference at {level}", uncertainty,
                    measurements=raw)


# role: count of points (a negative number denotes a minimum). Intervals
# have image-left then image-right endpoints, whose local heights may differ.
_ROLES = {
    "width": {"span": 2},
    "depth_projection": {"span": 2},
    "ratio": {"span": 2, "reference": 2},
    "narrowing": {"waist": 2, "reference": 2},
    "length_ratio": {"path": -2, "reference_path": -2},
    "length_difference": {"path": -2, "reference_path": -2},
    "drop": {"path": -2},
    "path_length": {"path": -2},
    "division": {"path": 3},
    "offset_y": {"first": 1, "second": 1},
    "offset_x": {"first": 1, "second": 1},
    "hem_clearance": {"hem": 1, "floor": 1},
    "asymmetry": {"span": 2, "axis": 1},
    "suspension": {"path": -3},
    "fold_density": {"transect": 2, "crests": -1},
}
_FRONTAL = {"width", "ratio", "narrowing", "asymmetry"}


def _points(scope, role, points, count):
    if not isinstance(points, list):
        raise ValueError("Expected a list of points")
    errors = []
    if any(not inside(scope, p) for p in points):
        errors.append(f"{role} outside crop")
    if len(points) < abs(count):
        errors.append(f"{role} incomplete boundaries or landmarks")
    if count > 0 and len(points) > count:
        raise ValueError(f"Too many points for {role}")
    if not errors and role in ("span", "reference", "waist", "transect"):
        if points[0][0] >= points[1][0]:
            errors.append(f"{role} span nonpositive or reversed")
    return errors


def _calculate(kind, points):
    """Compute only after validating the marks and shared projection."""
    spans = {k: p[1][0] - p[0][0] for k, p in points.items()
             if k in {"span", "waist", "reference", "transect"}}
    if kind in {"width", "depth_projection"}:
        return spans["span"], "px", "image-right x minus image-left x"
    if kind == "ratio":
        return spans["span"] / spans["reference"], "ratio", "horizontal span / reference span"
    if kind == "narrowing":
        return (100 * (1 - spans["waist"] / spans["reference"]), "%",
                "100 × (1 − waist span / named reference span)")
    if kind in {"offset_y", "offset_x"}:
        axis = 1 if kind == "offset_y" else 0
        return points["first"][0][axis] - points["second"][0][axis], "px", f"first minus second on {kind[-1]}"
    if kind == "hem_clearance":
        return points["floor"][0][1] - points["hem"][0][1], "px", "floor y minus hem y"
    if kind == "asymmetry":
        left, right = points["span"]
        axis = points["axis"][0][0]
        if left[1] != right[1] or left[1] != points["axis"][0][1] or not left[0] <= axis <= right[0]:
            raise ValueError("axis and lateral edges must correspond on the same scan")
        return right[0] + left[0] - 2 * axis, "px", "image-right extent minus image-left extent"
    if kind == "fold_density":
        (x0, y0), (x1, y1) = points["transect"]
        xs = [x for x, y in points["crests"]]
        if y0 != y1 or any(y != y0 or not x0 <= x < x1 for x, y in points["crests"]):
            raise ValueError("crests must cross the same horizontal transect [left, right)")
        if len(xs) != len(set(xs)):
            raise ValueError("duplicate fold crest")
        return len(xs) / spans["transect"], "crests/px", "distinct crest count / transverse span [left, right)"
    path = points["path"]
    (x0, y0), (x1, y1) = path[0], path[-1]
    if kind in {"length_ratio", "length_difference"}:
        other = points["reference_path"]
        reference = other[-1][1] - other[0][1]
        if reference <= 0 or y1 <= y0:
            raise ValueError("length comparisons require two positive projected drops")
        if kind == "length_ratio":
            return (y1 - y0) / reference, "ratio", "projected drop / matched reference drop"
        return (y1 - y0) - reference, "px", "projected drop minus matched reference drop"
    if kind == "drop":
        return y1 - y0, "px", "end y minus start y"
    if kind == "path_length":
        return sum(math.dist(a, b) for a, b in zip(path, path[1:])), "px", "traced polyline length"
    if kind == "division":
        if y1 <= y0 or not y0 <= path[1][1] <= y1:
            raise ValueError("division needs a positive enclosing projected length")
        return (path[1][1] - y0) / (y1 - y0), "ratio", "origin to division / origin to end on y"
    if x1 <= x0 or any(x < x0 or x > x1 for x, _ in path):
        raise ValueError("suspension needs two distinct anchors bracketing the path")
    offsets = [y - (y0 + (y1 - y0) * (x - x0) / (x1 - x0)) for x, y in path[1:-1]]
    return max(offsets), "px", "largest signed interior y drop below the line joining the anchors"


def measure(kind, scope, marks, *, alternatives=None):
    """Evaluate a single posed projection, with one named reference per call.

    Use separate narrowing calls for upper and lower references, declaring
    waist selection as preselected or local_minimum. Projected total lengths
    need comparable_path=True on both complete origin-to-end paths. For offsets
    positive means the first edge is farther down or to image right. No
    interpretation of endpoint offset as a total length difference. For folds
    count only identified crests, never inferred continuations.
    """
    choice(kind, _ROLES)
    roles = _ROLES[kind]
    fields(marks, (), roles)
    if alternatives is None:
        alternatives = {}
    if not isinstance(alternatives, dict):
        raise ValueError("Expected named joint alternative placements")
    raw = dict(kind=kind, scope=scope, marks=marks, alternatives=alternatives)
    plane = "frontal" if kind in _FRONTAL else "profile" if kind == "depth_projection" else "projected"
    errors = check_scope(scope, plane=plane, depth=len(roles) > 1 or kind == "division")
    points = {}
    for role, count in roles.items():
        if role not in marks:
            errors.append("missing " + role)
            continue
        m = marks[role]
        if not isinstance(m, dict):
            raise ValueError("Expected a named landmark")
        optional = ()
        if kind in {"length_ratio", "length_difference"}:
            optional = ("comparable_path",)
            if not flag(m.get("comparable_path", False)):
                errors.append(role + " has no verified comparable origin and path")
        if role == "waist":
            optional = ("selection",)
            if "selection" in m:
                choice(m["selection"], {"preselected", "local_minimum"})
            else:
                errors.append("state whether waist is preselected or a local minimum")
        fields(m, ("entity_id", "layer", "edge_id", "visibility", "points"), optional)
        text(m["entity_id"], m["layer"], m["edge_id"])
        if choice(m["visibility"], LIMITS | {"clear"}) != "clear":
            errors.append(role + " " + m["visibility"])
        if role not in {"reference", "reference_path", "second", "floor", "axis"} and (
                m["entity_id"] != scope["entity_id"] or m["layer"] != scope["layer"]):
            errors.append("different owner or layer for " + role)
        points[role] = m["points"]
        errors.extend(_points(scope, role, m["points"], count))
    if len(marks) == 2:
        ids = [(m["entity_id"], m["layer"], m["edge_id"]) for m in marks.values()]
        if ids[0] == ids[1]:
            errors.append("distinct named landmarks required")
    placements = {"nominal": points}
    for label, updates in alternatives.items():
        text(label)
        fields(updates, (), marks)
        if not updates or label == "nominal":
            raise ValueError("Name the changed boundary placements")
        for role, coords in updates.items():
            errors.extend(label + " " + e for e in _points(scope, role, coords, roles[role]))
        placements[label] = {**points, **updates}
    if errors:
        return invalid(errors, **raw)
    values = {}
    for label, placement in placements.items():
        try:
            value, unit, formula = _calculate(kind, placement)
            values[label] = number(value)
        except (ValueError, OverflowError) as exc:
            errors.append(f"{label} {exc}")
    if errors:
        return invalid(errors, **raw)
    denominator = "one " + scope["scale"] + " at " + scope["region"]
    for role in ("reference", "reference_path"):
        if role in marks:
            denominator += " relative to " + marks[role]["edge_id"]
    if kind == "fold_density":
        denominator += " on " + marks["transect"]["edge_id"]
    return measured(values["nominal"], unit, formula, denominator, scope["uncertainty"],
                    values=values, placement_range=[min(values.values()), max(values.values())],
                    **raw)
