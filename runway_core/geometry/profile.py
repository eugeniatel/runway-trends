"""D47, D53, D56, D58, D72. Sampled profiles without gap filling or smoothing."""

from copy import deepcopy
from itertools import groupby

from ..observations.storage import text, token
from .measurements import LIMITS, check_scope, choice, fields, inside, measure, number


def _union(intervals):
    merged = []
    for start, end in sorted(intervals):
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
        else:
            merged[-1][1] = max(merged[-1][1], end)
    return merged


def _scan(scope, row, scope_errors, selected):
    fields(row, ("name", "y", "axis", "intervals", "left", "right", "gaps"))
    name, y = row["name"], number(row["y"])
    text(name)
    errors = scope_errors[:]
    if not isinstance(row["intervals"], list) or not isinstance(row["gaps"], list):
        raise ValueError("Expected intervals and gap types")
    for end in ("left", "right"):
        if choice(row[end], {"clear"} | LIMITS) != "clear":
            errors.append(f"{end} boundary {row[end]}")
    included = []
    for part in row["intervals"]:
        fields(part, ("entity_id", "layer", "kind", "x"))
        text(part["entity_id"], part["layer"])
        kind = choice(part["kind"], {"clothing", "integrated", "body", "hair", "accessory", "footwear", "prop"})
        xs = part["x"]
        if not isinstance(xs, list) or len(xs) != 2 or number(xs[0]) >= number(xs[1]):
            raise ValueError("Supply both ends of each visible interval in image order")
        if not all(inside(scope, [x, y]) for x in xs):
            raise ValueError("Visible interval outside source crop")
        if scope["scale"] == "clothing" and kind not in {"clothing", "integrated"}:
            continue
        if selected is not None and (part["entity_id"], part["layer"]) not in selected:
            continue
        included.append(part)
    intervals = _union(p["x"] for p in included)
    if not intervals:
        errors.append("no visible target interval")
    if len(row["gaps"]) != max(0, len(intervals) - 1):
        raise ValueError("Identify each gap in the selected visible union")
    gaps = []
    for a, b, kind in zip(intervals, intervals[1:], row["gaps"]):
        choice(kind, {"opening", "stride", "occluded", "unresolved", "separation"})
        gaps.append(dict(kind=kind, x=[a[1], b[0]], width=b[0] - a[1]))
    result = dict(name=name, y=y, visible_union=intervals, gaps=gaps, reasons=errors,
                  visible_occupied_px=sum(end - start for start, end in intervals) if intervals else None,
                  span_px=None, image_right_minus_left_px=None, contributors=None)
    axis = row["axis"]
    if axis is not None and not inside(scope, [axis, y]):
        raise ValueError("Axis outside crop")
    if not errors:
        left, right = intervals[0][0], intervals[-1][1]
        result["span_px"] = right - left
        if axis is not None:
            if not left <= axis <= right:
                raise ValueError("The balance axis must be inside the span")
            result["image_right_minus_left_px"] = (right - axis) - (axis - left)
        result["contributors"] = [
            [dict(entity_id=p["entity_id"], layer=p["layer"]) for p in included if p["x"][i] == edge]
            for i, edge in enumerate((left, right))]
    return result


def profile(scope, rows, *, members=None):
    """Measure each supplied horizontal scan. 'left' and 'right' indicate
    target edge visibility *after* filtering, e.g. after excluding a bag.
    An interior occlusion leaves outer span possible, occupied width is
    visible union only. Extrema are sampled, not anatomical waist claims.
    Supply consecutive original pixel rows for observed projected area.
    Garment and region scans may name multiple member surfaces. A garment
    scan can include only its own layers. A regional scan may span owners.
    """
    errors = check_scope(scope, plane="frontal")
    selected = None
    if scope["scale"] in {"component", "garment", "region"}:
        selected = {(scope["entity_id"], scope["layer"])}
    if members is not None:
        if (scope["scale"] not in {"garment", "region"}
                or not isinstance(members, list) or not members):
            raise ValueError("Supply named members only for a garment or regional scan")
        selected = set()
        for member in members:
            fields(member, ("entity_id", "layer"))
            text(member["entity_id"], member["layer"])
            if scope["scale"] == "garment" and member["entity_id"] != scope["entity_id"]:
                raise ValueError("Another garment cannot supply this garment boundary")
            selected.add((member["entity_id"], member["layer"]))
        if len(selected) != len(members):
            raise ValueError("Duplicate profile member")
    if not isinstance(rows, list) or not rows:
        raise ValueError("Supply named levels in increasing image y order")
    scans = [_scan(scope, row, errors, selected) for row in rows]
    if len({s["name"] for s in scans}) != len(scans):
        raise ValueError("Duplicate level")
    slopes, changes = [], []
    for a, b in zip(scans, scans[1:]):
        dy = b["y"] - a["y"]
        if dy <= 0:
            raise ValueError("Expected distinct ordered levels")
        slope = None if a["reasons"] or b["reasons"] else (b["span_px"] - a["span_px"]) / dy
        slopes.append(slope)
        if len(slopes) >= 2:
            changes.append(None if None in slopes[-2:] else slope - slopes[-2])
    measured = [s for s in scans if not s["reasons"]]
    peak = max((s["span_px"] for s in measured), default=None)
    zones = [(width, [s["name"] for s in group]) for width, group in
             groupby(scans, key=lambda s: s["span_px"])]
    minima = []
    for (above, _), (w, names), (below, _) in zip(zones, zones[1:], zones[2:]):
        if None not in (above, w, below) and w < above and w < below:
            minima.append(names)
    # Sum only actual one-pixel bands. Sparse landmark scans cannot measure area.
    dense = all(int(s["y"]) == s["y"] and s["y"] + 1 <= scope["crop"][3] for s in scans)
    dense = dense and all(b["y"] - a["y"] == 1 for a, b in zip(scans, scans[1:]))
    area = None
    if dense and len(measured) == len(rows):
        area = sum(s["visible_occupied_px"] for s in scans)
    return dict(scope=deepcopy(scope), rows=deepcopy(rows), members=deepcopy(members), levels=scans,
                eligible_levels=len(rows), measured_levels=len(measured),
                widest_measured=[s["name"] for s in measured if s["span_px"] == peak],
                sampled_local_minima=minima, span_change_per_y=slopes, slope_changes=changes,
                visible_area_px2=area, smoothing="none")


def fold_progression(scope, sections, *, effect, orientation, distribution, regularity,
                     extent, mechanism=None, behavior=None):
    """D72. Each transect is independent, so crest splits and merges are allowed.

    Supply named sections in order, e.g. attachment, middle, release. The
    mechanism and behavior fields, if known, are separate observation pins.
    No construction or movement is inferred from changes in spacing.
    """
    text(effect, orientation, distribution, regularity, extent)
    for revision in (mechanism, behavior):
        if revision is not None:
            token(revision)
    if not isinstance(sections, list) or not sections:
        raise ValueError("Expected one or more fold sections")
    records = {}
    for section in sections:
        fields(section, ("name", "marks"), ("alternatives", "direction", "edge_definition",
                                            "overlap", "continuity", "graduation", "widths_px"))
        name = section["name"]
        text(name)
        if name in records:
            raise ValueError("Duplicate fold section")
        for k in ("direction", "edge_definition", "overlap", "continuity", "graduation"):
            if k in section:
                text(section[k])
        if "widths_px" in section:
            if not isinstance(section["widths_px"], list):
                raise ValueError("Expected fold widths")
            for w in section["widths_px"]:
                number(w, positive=True)
        density = measure("fold_density", scope, section["marks"], alternatives=section.get("alternatives"))
        result = dict(section=deepcopy(section), density=density)
        if density["valid"]:
            xs = sorted(x for x, _ in section["marks"]["crests"]["points"])
            result.update(count=len(xs), spacing_px=[b - a for a, b in zip(xs, xs[1:])])
        records[name] = result
    return dict(scope=deepcopy(scope), effect=effect, orientation=orientation,
                distribution=distribution, regularity=regularity, extent=extent,
                mechanism_revision=mechanism, behavior_revision=behavior, sections=records)
