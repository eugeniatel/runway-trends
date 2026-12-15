"""Single-frame clothing-mask geometry (D47, D53, D55, D56, D58, D61).

The subject is the union of visible clothing labels in the supplied foreground.
It includes sleeves and possibly multiple layers. No attempt to complete a
hidden edge, identify a garment or assign a natural waist or hip position.
All cutoffs are exploratory. Scores index contrast, not probability.
"""

from math import fsum, isclose
from statistics import median


_CLOTHING = {4, 5, 6, 7}
_SPREAD = "geo_lower_spread"
_NARROW = "geo_waist_narrow"
_COMMON = (
    "Clothing mask (4–7) in vertical deciles 0–9 from top. Use medians of "
    "horizontal span and occupied width separately. Require >=3 and >=2/3 "
    "usable rows per intervening and compared decile, each with >=6 cells "
    "and source pixels occupied, mask mean >=0.65, both edge scores >=0.45 "
    "and no indicated occlusion. Withhold for crop, gaps (>=10% span, visible "
    "leg or split pants), or common median interval <2/3 of narrowest. "
    "Require both median edges out >=1 cell from narrow to wide "
    "and both contrasts at threshold or higher varying each width by ±1 cell "
    "(minimum step 1 source pixel). Zero needs complete row support and "
    "joint contrast below threshold even under favorable edge placement. "
)
DEFINITIONS = {
    _SPREAD: _COMMON + (
        "Deciles 7 and 8 each >=20% wider than 5 and each >=50% lower "
        "labels (5–7). Projected spread only, sensitive to stride and openings."),
    _NARROW: _COMMON + (
        "First minimum median span among deciles 2–4 >=15% narrower than "
        "each of 1 and 5. Require >=50% upper labels (4,7) in 1 and >=50% "
        "lower (5–7) in 5. Geometric trough only. Waist placement and shaping "
        "remain unverified."),
}


def _validate(frame):
    if type(frame) is not dict:
        raise ValueError("Expected a segmentation frame")
    for name in ("width", "height", "source_width", "source_height"):
        size = frame.get(name)
        if type(size) is not int or not 0 < size <= 2**31 - 1:
            raise ValueError("Invalid dimension: " + name)
    for name in ("labels", "confidence", "rgb"):
        grid = frame.get(name)
        if (type(grid) is not list or len(grid) != frame["height"]
                or any(type(row) is not list or len(row) != frame["width"] for row in grid)):
            raise ValueError("Invalid grid: " + name)
    for labels, confidence, rgb in zip(frame["labels"], frame["confidence"], frame["rgb"]):
        for label, score, pixel in zip(labels, confidence, rgb):
            if type(label) is not int or not 0 <= label <= 17:
                raise ValueError("Invalid segmentation class")
            if type(score) not in (float, int) or not 0 <= score <= 1:
                raise ValueError("Expected finite confidence in [0,1]")
            if (type(pixel) is not list or len(pixel) != 3
                    or any(type(c) is not int or not 0 <= c <= 255 for c in pixel)):
                raise ValueError("Expected RGB bytes")


def _below(value, cutoff):
    # Multiplying coordinates by a nonintegral resize factor can put an
    # exact inclusive boundary a few floating-point units below the cutoff.
    return value < cutoff and not isclose(value, cutoff, rel_tol=1e-12)


def _row(y, labels, confidence, sx):
    # Keep class changes within the occupied union. Coordinates are half-open.
    runs = []
    occupied = 0
    for x, label in enumerate(labels):
        if label in _CLOTHING:
            if runs and runs[-1][1] == x and runs[-1][2] == label:
                runs[-1][1] += 1
            else:
                runs.append([x, x + 1, label])
            occupied += 1
    if not runs:
        return None
    left, right = runs[0][0], runs[-1][1]
    edge = min(confidence[left], confidence[right - 1])
    mean = fsum(confidence[x] for a, b, _ in runs for x in range(a, b)) / occupied
    gaps = sorted(set(labels[left:right]) - _CLOTHING)
    issues = []
    if left == 0 or right == len(labels):
        issues.append("side crop")
    elif labels[left - 1] or labels[right]:
        issues.append("possible edge occlusion")
    if any(k not in (0, 12, 13) for k in gaps):
        issues.append("interior occlusion")
    if edge < 0.45 or _below(mean, 0.65):
        issues.append("weak mask")
    if _below(min(occupied, occupied * sx), 6):
        issues.append("too narrow to resolve")
    return dict(y=y, runs=runs, span=right - left, occupied=occupied,
                gap_labels=gaps, edge_min=round(edge, 5),
                mean_confidence=round(mean, 5), issues=issues)


def _band(rows, start, stop, sx, sy):
    present = [row for row in rows[start:stop] if row]
    usable = [row for row in present if not row["issues"]]
    issues = sorted({issue for row in present for issue in row["issues"]})
    if len(present) < stop - start:
        issues.append("missing rows")
    band = dict(y=[start, stop], usable=len(usable), issues=issues,
                area_px2=sum(row["occupied"] for row in present) * sx * sy)
    if len(usable) < max(3, 2 * (stop - start) / 3):
        return band
    total = sum(row["occupied"] for row in usable)
    labels = [run for row in usable for run in row["runs"]]
    # Record independent medians. Median of differences need not equal
    # difference of medians when the center shifts during a step.
    band.update(
        mid_y_px=median(row["y"] + 0.5 for row in usable) * sy,
        left_px=median(row["runs"][0][0] for row in usable) * sx,
        right_px=median(row["runs"][-1][1] for row in usable) * sx,
        span_px=median(row["span"] for row in usable) * sx,
        occupied_px=median(row["occupied"] for row in usable) * sx,
        upper_share=sum(b - a for a, b, k in labels if k in (4, 7)) / total,
        lower_share=sum(b - a for a, b, k in labels if k in (5, 6, 7)) / total,
        split_rows=sum(row["occupied"] <= 0.9 * row["span"]
                       or any(row["gap_labels"])
                       or bool(row["gap_labels"] and any(k == 6 for _, _, k in row["runs"]))
                       for row in usable),
    )
    return band


def _profile(frame):
    w, h = frame["width"], frame["height"]
    sx, sy = frame["source_width"] / w, frame["source_height"] / h
    rows = [_row(y, labels, frame["confidence"][y], sx)
            for y, labels in enumerate(frame["labels"])]
    visible = [row for row in rows if row]
    out = dict(grid=[w, h], source=[frame["source_width"], frame["source_height"]],
               cell_px=[sx, sy], rows=visible, bands=[],
               axes="Grid x right, y down. Runs [start, stop, class] with exclusive stops. "
                    "Multiply by cell_px per axis for source pixels. Empty rows omitted.",
               anchor="First to last row qualifying in runs of >=3 rows with >=4 clothing "
                      "cells each. Decile boundaries rounded down.",
               area_scope="Raw projected clothing cells, including weak rows. Lower share "
                          "uses area in deciles 5–9 divided by area in 0–9.",
               mask_area_px2=sum(row["occupied"] for row in visible) * sx * sy)
    # Select extent before testing confidence. A weak middle or bottom region
    # must not silently cause rescaling of the rest of the profile.
    strong = [bool(row and row["occupied"] >= 4) for row in rows]
    starts = [i for i in range(h - 2) if all(strong[i:i + 3])]
    if not starts:
        return out, "insufficient continuous clothing mask"
    top, end = starts[0], starts[-1] + 3
    n = end - top
    out.update(extent_y=[top, end], drop_px=n * sy)
    if top == 0 or end == h or rows[0] or rows[-1]:
        return out, "vertical crop at clothing"
    if _below(min(n, n * sy), 30):
        return out, "fewer than 30 clothing rows or source pixels in height"
    bounds = [top + n * i // 10 for i in range(11)]
    bands = [_band(rows, a, b, sx, sy) for a, b in zip(bounds, bounds[1:])]
    out["bands"] = bands
    supported = [row for row in rows[top:end] if row and not row["issues"]]
    peak = max((row["span"] for row in supported), default=None)
    out["widest_rows"] = [row["y"] for row in supported if row["span"] == peak]
    out["lower_half_area_share"] = (sum(b["area_px2"] for b in bands[5:])
                                    / sum(b["area_px2"] for b in bands))
    out["span_to_drop"] = [b["span_px"] / (n * sy) if "span_px" in b else None
                           for b in bands]
    out["span_change_per_y"] = [
        (b["span_px"] - a["span_px"]) / (b["mid_y_px"] - a["mid_y_px"])
        if "span_px" in a and "span_px" in b else None
        for a, b in zip(bands, bands[1:])]
    return out, None


def _compare(narrow, wide, spreading, step):
    """Contrast relative to the specified reference. Vary each span by one
    cell (half a cell per outer edge). This is a sensitivity check only.
    """
    def contrast(name, shift):
        a = narrow[name] - shift
        b = wide[name] + shift
        return (b - a) / (a if spreading else b)

    metrics = ("span_px", "occupied_px")
    return dict(
        span_change=contrast("span_px", 0),
        occupied_change=contrast("occupied_px", 0),
        joint_range=[min(contrast(key, shift) for key in metrics) for shift in (-step, step)],
        left_out_px=narrow["left_px"] - wide["left_px"],
        right_out_px=wide["right_px"] - narrow["right_px"],
    )


def _screen(profile, feature):
    bands = profile["bands"]
    spread = feature == _SPREAD
    needed = range(5, 9) if spread else range(1, 6)
    for i in needed:
        b = bands[i]
        if "span_px" not in b or "side crop" in b["issues"]:
            why = ", ".join(b["issues"]) or "insufficient rows"
            return "x", f"Decile {i} has {b['usable']} usable rows ({why}).", None, {}
    if spread:
        if min(bands[i]["lower_share"] for i in (7, 8)) < 0.5:
            return "x", "Lower clothing labels below half in decile 7 or 8.", None, {}
        levels, refs, cutoff = [5], [7, 8], 0.20
    else:
        if bands[1]["upper_share"] < 0.5 or bands[5]["lower_share"] < 0.5:
            return "x", "Missing upper or lower clothing majority around search zone.", None, {}
        minimum = min(bands[i]["span_px"] for i in (2, 3, 4))
        levels = [i for i in (2, 3, 4) if bands[i]["span_px"] == minimum]
        refs, cutoff = [1, 5], 0.15
    step = max(profile["cell_px"][0], 1.0)
    # Retain all tied minimum locations and use the first to describe contrast.
    base = bands[levels[0]]
    pairs = [_compare(base, bands[i], spread, step) for i in refs]
    low, high = (min(p["joint_range"][j] for p in pairs) for j in (0, 1))
    joint = min(min(p["span_change"], p["occupied_change"]) for p in pairs)
    score = round(max(0.0, min(1.0, joint / (2 * cutoff))), 6)
    # Require a common horizontal corridor even in intervening deciles.
    # A split step or a second, offset patch can mimic a change of outline.
    overlap = min(bands[i]["right_px"] for i in needed) - max(bands[i]["left_px"] for i in needed)
    alignment = max(0, overlap) / min(bands[i]["right_px"] - bands[i]["left_px"] for i in needed)
    detail = dict(narrow_deciles=levels, wide_deciles=refs, comparisons=pairs,
                  cutoff=cutoff, sensitivity_px=step, shared_span_fraction=alignment)
    changes = ", ".join(f"{p['span_change']:+.0%}/{p['occupied_change']:+.0%}" for p in pairs)
    cue = (f"{'Spread' if spread else 'Trough'} {levels[0]} vs {refs[0]},{refs[1]} "
           f"(span/occupied) {changes}.")
    if any(bands[i]["split_rows"] for i in needed):
        return "?", cue + " Gap or stride may alter widths.", score, detail
    if _below(alignment, 2 / 3):
        return "?", cue + " Outlines shift sideways.", score, detail
    if _below(high, cutoff):
        if any(bands[i]["issues"] for i in needed):
            return "?", cue + " Incomplete edge coverage.", score, detail
        return "0", cue + " Below joint cutoff.", score, detail
    if any(_below(min(p["left_out_px"], p["right_out_px"]), step) for p in pairs):
        return "?", cue + " Bilateral change unresolved.", score, detail
    if _below(low, cutoff):
        return "?", cue + " Sensitive to edge placement.", score, detail
    return "1", cue + " Bilateral image contrast only.", score, detail


def analyze(frame):
    """Return draft screens, measured contrasts and the reusable mask profile.

    Measurements locate cues by decile and row, leaving anatomical regions
    empty because the clothing-relative landmarks do not establish them.
    """
    _validate(frame)
    profile, reason = _profile(frame)
    result = dict(tests={}, cues={}, scores={}, regions={}, measurements={}, profile=profile,
                  limits="One projected clothing union. Pose, sleeve position, layers, "
                         "view and segmentation may change the outline. No verified waist "
                         "landmark, fit, garment boundary, motion or 3D volume.",
                  score_rule="Minimum signed proportional change / twice the cutoff, "
                             "clipped to [0,1]. Ambiguity flags take precedence.")
    for key in DEFINITIONS:
        code, cue, score, detail = (("x", reason, None, {}) if reason else _screen(profile, key))
        result["tests"][key] = code
        result["cues"][key] = cue
        result["scores"][key] = score
        result["measurements"][key] = detail
    return result
