"""Projected measurements on supplied arrays, landmarks and masks only.

All coordinates use the original array's top-left origin, positive x to the
right and positive y down. No image decoding, color inference or localization.
"""

from math import hypot, isfinite
from statistics import median

from ..observations.storage import text


def _linear(channel):
    c = channel / 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def oklab(rgb):
    """D100. Encoded 8-bit sRGB, D65, Ottosson matrices, L on the 0–1 scale."""
    if (not isinstance(rgb, (tuple, list)) or len(rgb) != 3 or
            any(type(c) is not int or not 0 <= c <= 255 for c in rgb)):
        raise ValueError("Expected three 8-bit sRGB channels")
    r, g, b = map(_linear, rgb)
    l = (0.4122214708*r + 0.5363325363*g + 0.0514459929*b) ** (1/3)
    m = (0.2119034982*r + 0.6806995451*g + 0.1073969566*b) ** (1/3)
    s = (0.0883024619*r + 0.2817188376*g + 0.6299787005*b) ** (1/3)
    return [0.2104542553*l + 0.7936177850*m - 0.0040720468*s,
            1.9779984951*l - 2.4285922050*m + 0.4505937099*s,
            0.0259040371*l + 0.7827717662*m - 0.8086757660*s]


def _point(p, *, pixel=False):
    if not isinstance(p, (list, tuple)) or len(p) != 2:
        raise ValueError("Expected an (x, y) point")
    for v in p:
        if pixel:
            if type(v) is not int or v < 0:
                raise ValueError("Expected a nonnegative integer pixel index")
        elif type(v) not in (int, float) or not isfinite(v):
            raise ValueError("Expected finite coordinates")
    return tuple(p)


def _mask(points):
    return {_point(p, pixel=True) for p in points}


def _withheld(reason):
    return dict(value=None, missing=reason)


def _sample(pixels, center, radius, mask):
    x, y = center
    values, raw = [], []
    for j in range(y - radius, y + radius + 1):
        for i in range(x - radius, x + radius + 1):
            if (i, j) not in mask:
                return None
            rgb = pixels[j][i]
            values.append(oklab(rgb))
            raw.append(list(rgb))
    return dict(center=list(center), rgb=raw, lab=[median(axis) for axis in zip(*values)],
                chroma=median(hypot(a, b) for _, a, b in values),
                lightness_range=[min(v[0] for v in values), max(v[0] for v in values)],
                channel_limit=any(c in (0, 255) for rgb in raw for c in rgb))


def local_contrast(pixels, centers, masks, *, reference, patch=3, displacement=1):
    """D193, D201, D212. Supply one sRGB raster and three disjoint masks.

    Keys are target, left and right in IMAGE coordinates. Masks are the
    inspected usable pixels per site, excluding seam, shadows, clipping,
    textile boundaries and occlusion. A channel endpoint is flagged separately.
    Test all independent integer shifts in the specified square. No interpolation.
    """
    names = ("target", "left", "right")
    if not all(isinstance(x, dict) and set(x) == set(names) for x in (centers, masks)):
        raise ValueError("Provide target and both image-side centers and masks")
    text(reference)
    if (type(patch) is not int or patch < 1 or patch % 2 == 0 or
            type(displacement) is not int or displacement < 0):
        raise ValueError("Expected an odd patch width and nonnegative integer displacement")
    if not pixels or not pixels[0] or any(len(row) != len(pixels[0]) for row in pixels):
        raise ValueError("Expected one rectangular sRGB raster")
    height, width = len(pixels), len(pixels[0])
    centers = {name: _point(centers[name], pixel=True) for name in names}
    if not centers["left"][0] < centers["target"][0] < centers["right"][0]:
        raise ValueError("Image references must flank the target")
    masks = {name: _mask(masks[name]) for name in names}
    used = set().union(*masks.values())
    if any(x >= width or y >= height for x, y in used) or len(used) != sum(map(len, masks.values())):
        raise ValueError("Use non-overlapping masks inside one image")
    result = dict(reference=reference, patch=patch, displacement=displacement, size=[width, height],
                  centers={k: list(p) for k, p in centers.items()},
                  method="sRGB8 D65 to OKLab v1, per-pixel conversion then patch medians",
                  axes="x right and y down from upper left, zero based")
    samples, limits = {}, {}
    offsets = range(-displacement, displacement + 1)
    for name in names:
        x, y = centers[name]
        sample = _sample(pixels, (x, y), patch // 2, masks[name])
        if sample is None:
            return dict(result, **_withheld(f"Unusable or clipped patch at {name}"))
        samples[name] = sample
        ls = []
        channel_limit = False
        for dx in offsets:
            for dy in offsets:
                shifted = _sample(pixels, (x + dx, y + dy), patch // 2, masks[name])
                if shifted is not None:
                    ls.append(shifted["lab"][0])
                    channel_limit |= shifted["channel_limit"]
        limits[name] = dict(low=min(ls), high=max(ls), tested=len(ls), channel_limit=channel_limit)
    t, l, r = (samples[name]["lab"] for name in names)
    lower = limits["target"]["low"]
    upper = limits["target"]["high"]
    complete = all(x["tested"] == len(offsets)**2 for x in limits.values())
    by_side = {}
    for name in ("left", "right"):
        flank = samples[name]
        by_side[name] = dict(delta_lab=[x-y for x, y in zip(t, flank["lab"])],
                             delta_chroma=samples["target"]["chroma"]-flank["chroma"],
                             delta_L_range=[lower-limits[name]["high"], upper-limits[name]["low"]])
    result.update(value=t[0] - (l[0] + r[0])/2, unit="signed OKLab L difference",
                  denominator="One target against the mean of two same-image reference medians",
                  calculation="median L at target minus mean of left and right patch medians",
                  samples=samples, limits=limits, by_side=by_side, complete=complete,
                  reference_difference=l[0]-r[0], delta_L_range=[
                      lower - (limits["left"]["high"] + limits["right"]["high"])/2,
                      upper - (limits["left"]["low"] + limits["right"]["low"])/2],
                  uncertainty="Only tested placements within supplied masks. Lighting and "
                              "reference selection remain potential sources of variation.")
    return result


def lip_contrast_cues(result):
    """For the specific D201 question, abstain on displacement or flank ambiguity."""
    if result["reference"] != "flanking skin":
        raise ValueError("Shoulder or garment colors cannot replace local skin references")
    if result["value"] is None:
        return dict(visibility="insufficient_resolution", limitation=result["missing"])
    if any(x["channel_limit"] for x in result["limits"].values()):
        return dict(visibility="partial", limitation="Channel endpoint in a patch. Check clipping.")
    cues = dict(visibility="clear", observed=["same_image", "both_flanks", "clean_patches"])
    if not result["complete"] or result["displacement"] == 0:
        cues["limitation"] = "Displacement check incomplete."
        return cues
    ranges = {k: v["delta_L_range"] for k, v in result["by_side"].items()}
    if all(high < 0 for _, high in ranges.values()):
        cues["observed"].extend(["below_left", "below_right", "stable_displacement"])
    elif any(low >= 0 for low, _ in ranges.values()):
        cues["observed"].append("at_or_above_a_flank_stably")
        cues["negative_coverage"] = "Both flanks and all declared independent shifts inspected."
    else:
        cues["limitation"] = "Relative lightness changes with placement."
    return cues


LANDMARKS = {
    "hair_drop": ("shoulder", "waist", "main_edge"),
    "part_offset": ("left_head", "right_head", "midline", "part"),
    "eye_extension": ("inner", "outer", "wing"),
    "nail_projection": ("base", "digit_tip", "free_edge", "wall_a", "wall_b"),
    "lip_offset": ("left_corner", "right_corner", "border", "colored_edge"),
}


def placement(kind, points, *, suitable, view, limitation=None):
    """D187–188, D196, D199 and D204. Supply visible, comparable landmarks.

    Hair drop uses image y. Head width uses x at one level. Eye extension
    projects past the outer corner. Lip offset is perpendicular to the
    mouth axis, positive toward image down. Nail width is perpendicular to
    the digit axis. Re-run with alternate placements to check sensitivity.
    """
    text(kind, view)
    if kind not in LANDMARKS or type(suitable) is not bool or not isinstance(points, dict):
        raise ValueError("Expected a named measurement, suitability and landmark dictionary")
    names = LANDMARKS[kind]
    if set(points) - set(names):
        raise ValueError("Unexpected landmark")
    points = {k: list(_point(p)) for k, p in points.items() if p is not None}
    info = dict(landmarks=points, view=view, kind=kind, unit="projected ratio",
                axes="x right and y down from upper left")
    if not suitable:
        text(limitation)
        return dict(info, **_withheld(limitation))
    if limitation is not None:
        raise ValueError("Withhold unsuitable geometry explicitly")
    if kind == "hair_drop" and view != "rear":
        return dict(info, **_withheld("Need a comparable rear view"))
    if set(points) != set(names):
        return dict(info, **_withheld("Hidden reference or endpoint"))
    first, second, *rest = (points[key] for key in names)
    dx, dy = second[0]-first[0], second[1]-first[1]
    span = hypot(dx, dy)
    if not span:
        return dict(info, **_withheld("Zero reference span"))

    def normal(a, b):
        return ((b[1]-a[1])*dx - (b[0]-a[0])*dy)/span

    if kind == "hair_drop":
        length, span = rest[0][1]-first[1], dy
        denominator = "Vertical shoulder-to-waist distance"
    elif kind == "part_offset":
        length, span = rest[1][0]-rest[0][0], dx
        denominator = "Visible head width at part level"
    elif kind == "lip_offset":
        if dx <= 0:
            return dict(info, **_withheld("Order mouth corners from image left to right"))
        length = normal(*rest)
        denominator = "Visible mouth width"
    else:
        length = ((rest[0][0]-second[0])*dx + (rest[0][1]-second[1])*dy)/span
        denominator = "Visible eye corner span"
        if kind == "nail_projection":
            span = abs(normal(rest[1], rest[2]))
            denominator = "Visible nail width perpendicular to the digit"
    if span <= 0:
        return dict(info, **_withheld("Nonpositive reference span"))
    return dict(info, value=length/span, numerator_px=length, denominator_px=span,
                denominator=denominator, calculation="Signed displacement / " + denominator.lower(),
                uncertainty="Projected dimensions conditional on the traced landmarks and pose.")


def contribution(fashion_objects, fields, *, assessable):
    """D184, D193 and D215. Same-view projected masks, no hidden-area reconstruction."""
    if not isinstance(fields, dict) or not fields:
        raise ValueError("Name the regional masks")
    text(*fields)
    base, support = _mask(fashion_objects), _mask(assessable)
    regions = {key: _mask(points) for key, points in fields.items()}
    union = set().union(*regions.values())
    if not (base | union) <= support:
        raise ValueError("Unassessable pixels cannot count as visible")
    if not support:
        return _withheld("Empty assessable area")
    return dict(regions={name: len(points) for name, points in regions.items()},
                field_union=len(union), overlap=len(union & base), net_added=len(union - base),
                combined=len(base | union), assessable=len(support),
                value=len(union)/len(support), unit="projected area fraction",
                denominator="Declared assessable pixels in this projection",
                calculation="Union of specified fields / assessable area",
                uncertainty="Mask overlap alone cannot establish continuity or physical contact.")


def relative_motion(frames, *, landmark, section):
    """D192/D214. Compare manually tracked endpoints in a local reference frame.

    Each input is (sweep packet, origin, reference, endpoint). The reference
    direction could run from ear to ear. Positions are normalized to its span.
    Supply None for hidden points. Missing tracking, edits or a change in
    camera track split the trajectory. No persistence across unobserved spans.
    """
    text(landmark, section)
    if not isinstance(frames, (tuple, list)) or not frames:
        raise ValueError("Supply matched frames in source order")
    scopes, seen, series, steps = set(), set(), [], []
    previous = None
    for packet, origin, reference, endpoint in frames:
        view = packet["view"]
        scopes.add(tuple(view[k] for k in ("event_id", "appearance_id", "subject_id")))
        if len(scopes) != 1 or view["view_id"] in seen:
            raise ValueError("Follow the same wearer through distinct views")
        seen.add(view["view_id"])
        track = tuple(view[k] for k in ("source_id", "capture_id", "capture_subject",
                                       "role", "state_id"))
        row = dict(view=view,
                   origin=origin, reference=reference, endpoint=endpoint, time_ms=view["start_ms"])
        series.append(row)
        if (view["usable"] != 1 or view["edit"] != "continuous" or view["role"] == "replay"
                or view["start_ms"] is None or view["end_ms"] is not None
                or any(p is None for p in (origin, reference, endpoint))):
            row["missing"] = "Need a continuous matched frame and three visible landmarks"
            previous = None
            continue
        (x, y), (x1, y1), (x2, y2) = map(_point, (origin, reference, endpoint))
        dx, dy = x1-x, y1-y
        squared = dx**2 + dy**2
        if not squared:
            raise ValueError("Zero local reference span")
        row["position"] = [((x2-x)*dx + (y2-y)*dy)/squared,
                           ((y2-y)*dx - (x2-x)*dy)/squared]
        timed = view["timebase_verified"] == 1 and view["playback"] == 1 and view["role"] == "walk"
        if previous and previous[0] == track:
            _, prior, prior_timed = previous
            delta = row["time_ms"] - prior["time_ms"]
            if delta <= 0:
                raise ValueError("Order distinct source instants within a track")
            steps.append(dict(start=prior["view"]["view_id"], end=view["view_id"],
                              elapsed_ms=delta if timed and prior_timed else None,
                              displacement=[a-b for a, b in zip(row["position"], prior["position"])]))
        previous = track, row, timed
    return dict(landmark=landmark, section=section, positions=series, steps=steps,
                unit="local reference spans", stage="draft",
                uncertainty="Projected motion only. Camera viewpoint and depth remain confounders.")
