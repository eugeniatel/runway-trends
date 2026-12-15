"""Direct resemblance of visible clothing at gallery positions (D47–48, D166–174).

These are uncalibrated retrieval cues. A close pair can reflect pose, styling,
a common category or errors in both masks. No review, unions or transitive links.
Only the supplied grid enters the descriptor. Gallery and source references
identify rows and partition the rankings, never the numerical comparisons.
"""

from itertools import combinations
import re
from statistics import median

__all__ = ["describe", "analyze"]

_VERSION = "clothing-profiles-v1"
_SCOPES = {"ensemble": (4, 5, 6, 7), "upper": (4,), "lower": (5, 6)}
_BANDS = 12
_MIN_COMMON = 8
_MIN_CONFIDENCE = 0.5
_TOP = 5
_FLAGS = ("edge_crop", "possible_occlusion", "weak_mask", "sparse")


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _vector(value, length):
    return isinstance(value, list) and len(value) == length


def _check_frame(frame):
    if not isinstance(frame, dict) or not all(
            _integer(frame.get(k), 1, 2**31 - 1)
            for k in ("width", "height", "source_width", "source_height")):
        raise ValueError("Expected positive grid and source dimensions")
    w, h = frame["width"], frame["height"]
    for key in ("labels", "confidence", "rgb"):
        if not _vector(frame.get(key), h) or any(not _vector(r, w) for r in frame[key]):
            raise ValueError("Grid dimensions disagree for " + key)
    if any(not _integer(v, 0, 17) for row in frame["labels"] for v in row):
        raise ValueError("Invalid class")
    if any(type(v) not in (float, int) or not 0 <= v <= 1
           for row in frame["confidence"] for v in row):
        raise ValueError("Invalid model confidence")
    if any(not _vector(p, 3) or not all(_integer(v, 0, 255) for v in p)
           for row in frame["rgb"] for p in row):
        raise ValueError("Expected three byte values per RGB pixel")


def _line(frame, y, xs):
    """Local class layout and unsigned internal contrast in image thirds.

    Split pixel area at third boundaries in integer thirds of one pixel.
    Differences never cross the mask or a class boundary. Use only contrast
    magnitude, not hue, absolute brightness or polarity.
    """
    labels, rgb, confidence = frame["labels"], frame["rgb"], frame["confidence"]
    left, right = xs[0], xs[-1]
    span = right - left + 1
    layout, edges = [0] * 12, [0] * 6
    for x in xs:
        label = labels[y][x]
        start = 3 * (x - left)
        for k in range(start, start + 3):
            layout[4 * (k // span) + label - 4] += 1
        third = (start + 1) // span
        for axis, (u, v) in enumerate(((x - 1, y), (x, y - 1))):
            if (u < 0 or v < 0 or labels[v][u] != label
                    or confidence[v][u] < _MIN_CONFIDENCE):
                continue
            delta = max(abs(a - b) for a, b in zip(rgb[y][x], rgb[v][u]))
            # Suppress tiny fluctuations and cap the influence of hard edges.
            edges[2 * third + axis] += max(0, min(64, delta) - 8)
    return span, len(xs), left + right, layout, edges


def _profile(frame, classes):
    """Preserve horizontal gaps. Do not extrapolate through missing scanlines."""
    w, h = frame["width"], frame["height"]
    flags = set()
    lines = []
    extent = []
    raw = kept = 0
    for y, row in enumerate(frame["labels"]):
        marked = [x for x, label in enumerate(row) if label in classes]
        xs = [x for x in marked if frame["confidence"][y][x] >= _MIN_CONFIDENCE]
        raw += len(marked)
        kept += len(xs)
        if len(xs) < 2:
            continue
        extent.append(y)
        if y in (0, h - 1) or xs[0] == 0 or xs[-1] == w - 1:
            flags.add("edge_crop")
        if xs[0] == 0 or xs[-1] == w - 1:
            continue
        window = range(xs[0] - 1, xs[-1] + 2)
        if any(row[x] in (2, 8, 14, 15, 16, 17) for x in window):
            flags.add("possible_occlusion")
            # A belt, bag or scarf interrupting or touching this line can
            # create false narrowing. Keep its height but withhold its span.
            if any(row[x] in (8, 16, 17) and frame["confidence"][y][x] >= _MIN_CONFIDENCE
                   for x in window):
                continue
        lines.append((y, xs))
    if kept * 2 < raw:
        flags.add("weak_mask")
    if len(lines) < 6 or sum(len(xs) for _, xs in lines) < 24:
        flags.add("sparse")
    if "weak_mask" in flags or "sparse" in flags:
        return dict(raw=raw, kept=kept, flags=sorted(flags), extent=None, bands=[])

    # Fractional row allocation makes the normalized bands independent of
    # grid rounding. All quantities remain integer sums for compact replay.
    top, end = extent[0], extent[-1] + 1
    drop = end - top
    bands = [[0, 0, 0, 0, [0] * 12, [0] * 6] for _ in range(_BANDS)]
    for y, xs in lines:
        span, occupied, middle, layout, edges = _line(frame, y, xs)
        start = (y - top) * _BANDS
        stop = start + _BANDS
        for i in range(start // drop, (stop - 1) // drop + 1):
            area = min(stop, (i + 1) * drop) - max(start, i * drop)
            band = bands[i]
            band[0] += area
            band[1] += area * span
            band[2] += area * occupied
            band[3] += area * middle
            for target, values in zip(band[4:], (layout, edges)):
                for k, value in enumerate(values):
                    target[k] += area * value
    return dict(raw=raw, kept=kept, flags=sorted(flags), extent=[top, end], bands=bands)


def describe(frame):
    """Extract comparable clothing profiles without reading prior annotations."""
    _check_frame(frame)
    return dict(version=_VERSION, grid=[frame["width"], frame["height"]],
                source=[frame["source_width"], frame["source_height"]],
                profiles={name: _profile(frame, ids) for name, ids in _SCOPES.items()})


def _prepare(profile, grid, source):
    """Validate serialized sums and scale each axis back to the source view."""
    w, h = grid
    if (not isinstance(profile, dict)
            or not _integer(profile.get("raw"), 0, w * h)
            or not _integer(profile.get("kept"), 0, profile["raw"])
            or not isinstance(profile.get("flags"), list)
            or any(flag not in _FLAGS for flag in profile["flags"])
            or "extent" not in profile or "bands" not in profile):
        raise ValueError("Invalid clothing profile")
    extent, bands = profile["extent"], profile["bands"]
    if "sparse" in profile["flags"] or "weak_mask" in profile["flags"]:
        if extent is not None or bands != []:
            raise ValueError("Unusable mask with supplied bands")
        return [None] * _BANDS
    if (not _vector(extent, 2) or not _integer(extent[0], 0, h - 1)
            or not _integer(extent[1], extent[0] + 6, h) or not _vector(bands, _BANDS)
            or profile["kept"] < max(24, profile["raw"] / 2)):
        raise ValueError("Invalid profile extent or support")
    drop = extent[1] - extent[0]
    scale = (source[0] * h) / (w * source[1] * drop)
    out, total = [], 0
    for band in bands:
        if not _vector(band, 6):
            raise ValueError("Invalid band")
        area, span, occupied, middle, layout, edges = band
        if (not _integer(area, 0, drop) or not _integer(span, 2 * area, w * area)
                or not _integer(occupied, 2 * area, span)
                or not _integer(middle, 0, 2 * w * area)
                or not _vector(layout, 12) or not _vector(edges, 6)
                or any(not _integer(n, 0, 3 * occupied) for n in layout)
                or sum(layout) != 3 * occupied
                or any(not _integer(n, 0, 56 * occupied) for n in edges)):
            raise ValueError("Invalid band measurement")
        total += occupied
        if 2 * area < drop:
            out.append(None)
        else:
            out.append([span / area * scale, occupied / area * scale,
                        middle / (2 * area) * scale,
                        [n / (3 * occupied) for n in layout], edges])
    if not 24 * _BANDS <= total <= profile["kept"] * _BANDS:
        raise ValueError("Profile support disagrees with mask")
    centers = [b[2] for b in out if b]
    if centers:
        axis = median(centers)
        for b in out:
            if b:
                b[2] -= axis
    return out


def _read(row):
    if (not isinstance(row, dict) or not isinstance(row.get("gallery"), str)
            or not row["gallery"].strip() or not _integer(row.get("number"), 1, 2**31 - 1)
            or not isinstance(row.get("sha256"), str)
            or not re.fullmatch("[0-9a-f]{64}", row["sha256"])):
        raise ValueError("Invalid gallery position or SHA-256")
    d = row.get("descriptor")
    if (not isinstance(d, dict) or d.get("version") != _VERSION
            or any(not _vector(d.get(k), 2) or not all(_integer(n, 1, 2**31 - 1) for n in d[k])
                   for k in ("grid", "source"))
            or not isinstance(d.get("profiles"), dict) or d["profiles"].keys() != _SCOPES.keys()):
        raise ValueError("Expected a current clothing descriptor")
    prepared = {k: _prepare(d["profiles"][k], d["grid"], d["source"]) for k in _SCOPES}
    ref = {k: row[k] for k in ("gallery", "number", "sha256")}
    ref["flags"] = {k: list(d["profiles"][k]["flags"]) for k in _SCOPES}
    ref["bands"] = {k: sum(bool(b) for b in prepared[k]) for k in _SCOPES}
    return ref, prepared


def _compare(left, right, *, regional=False):
    joint = [(i, a, b) for i, (a, b) in enumerate(zip(left, right)) if a and b]
    n = len(joint)
    if n < _MIN_COMMON:
        result = dict(bands=n, score=None, shape=None, layout=None, contrast=None)
        if regional:
            result["thirds"] = [None] * 3
        return result
    shape = layout = 0.0
    thirds = [[], [], []]
    for i, a, b in joint:
        span = min(a[0], b[0]) / max(a[0], b[0])
        fill = min(a[1], b[1]) / max(a[1], b[1])
        alignment = max(0, 1 - 2 * abs(a[2] - b[2]) / (a[0] + b[0]))
        form = 0.45 * span + 0.35 * fill + 0.20 * alignment
        placement = sum(min(x, y) for x, y in zip(a[3], b[3]))
        shape += form
        layout += placement
        if regional:
            thirds[3 * i // _BANDS].append((0.55 * form + 0.25 * placement) / 0.80)
    shape /= n
    layout /= n
    # Compare spatial distributions only when both have appreciable signal.
    # Two textureless regions cannot supply positive edge correspondence.
    xmass = sum(sum(a[4]) for _, a, _ in joint)
    ymass = sum(sum(b[4]) for _, _, b in joint)
    contrast = None
    score = 0.55 * shape + 0.25 * layout
    if min(xmass, ymass) >= 6 * 56 * _BANDS:
        contrast = sum(min(x / xmass, y / ymass) for _, a, b in joint
                       for x, y in zip(a[4], b[4]))
        score += 0.20 * contrast
        contrast = round(contrast, 5)
    else:
        score /= 0.80
    result = dict(bands=n, score=round(score, 5), shape=round(shape, 5),
                  layout=round(layout, 5), contrast=contrast)
    if regional:
        result["thirds"] = [round(sum(t) / len(t), 5) if len(t) >= 3 else None for t in thirds]
    return result


def _rank(candidates):
    ranked = {}
    for key in ("score", "shape", "upper", "lower"):
        order = sorted((-pair[key], j) for j, pair in candidates if pair[key] is not None)
        ranked[key] = [j for _, j in order[:_TOP]]
    return ranked


def analyze(rows):
    """Compare all unordered pairs. Every returned index resolves in positions."""
    if not isinstance(rows, list):
        raise ValueError("Expected a list of gallery positions")
    positions, profiles, seen = [], [], set()
    for row in rows:
        ref, profile = _read(row)
        key = ref["gallery"], ref["number"]
        if key in seen:
            raise ValueError("Repeated gallery position")
        seen.add(key)
        positions.append(ref)
        profiles.append(profile)

    pairs = []
    rivals = [dict(within=[], across=[]) for _ in positions]
    for i, j in combinations(range(len(rows)), 2):
        a, b = profiles[i], profiles[j]
        pair = dict(left=i, right=j, **_compare(a["ensemble"], b["ensemble"], regional=True))
        for name in ("upper", "lower"):
            pair[name] = _compare(a[name], b[name])["score"]
        if positions[i]["sha256"] == positions[j]["sha256"]:
            pair["repeated_source"] = True
        pairs.append(pair)
        pool = "within" if positions[i]["gallery"] == positions[j]["gallery"] else "across"
        rivals[i][pool].append((j, pair))
        rivals[j][pool].append((i, pair))
    neighbors = [dict(index=i, within=_rank(r["within"]), across=_rank(r["across"]))
                 for i, r in enumerate(rivals)]
    return dict(
        version=_VERSION, positions=positions, pairs=pairs, neighbors=neighbors,
        scope=dict(
            unit="Unreviewed direct comparison of two gallery positions, assumed comparable views.",
            ensemble="Visible clothing labels 4–7, excluding body, accessories and footwear.",
            upper="Label 4 alone, normalized to its own extent.",
            lower="Labels 5–6 alone, normalized together. Label 7 only enters the ensemble.",
            mask="Model confidence at least 0.5 on half the marked pixels or more. "
                 "Require six usable rows and 24 cells. Skip side crops and lines touching "
                 "a supported bag, scarf or belt. Other occlusion can remain.",
            bands="Twelve equal heights per scope. A band needs half its rows and a pair needs eight bands.",
            thirds="Top, middle and bottom of the ensemble extent, independent of body landmarks. "
                   "Shape and layout only, reweighted over three or more shared bands per third.",
            shape="Mean of span ratio (45%), occupied width ratio (35%) and center alignment (20%). "
                  "Source aspect corrected, relative to visible drop and median band center.",
            layout="Mean overlap of class shares by image left, center and right third of each span.",
            contrast="Overlap of normalized within-class x/y contrast by band and third. "
                     "Absolute color and contrast polarity excluded.",
            score="55% shape, 25% layout, 20% contrast. Renormalized when contrast unavailable. "
                  "Upper and lower repeat this calculation independently.",
            neighbors="First five scored global indexes per scope and pool, descending, ties by index. "
                      "Check all pairs for ties and competing configurations."),
        uncertainty=dict(
            unscored=sum(p["score"] is None for p in pairs),
            no_contrast=sum(p["score"] is not None and p["contrast"] is None for p in pairs),
            evidence="Null means insufficient comparable support. A score is conditional on visible bands. "
                     "Check position flags for cropping, occlusion and weak or sparse masks.",
            limits="Uncalibrated. Pose, framing, segmentation, lighting and styling can change rankings. "
                   "No concealed edges, construction, identity, family membership or order inferred."),
        automatic_merges=False)
