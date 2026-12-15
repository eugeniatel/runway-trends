"""Unreviewed, frame-local proposals from a foreground parsing mask.

A component is one edge-connected patch of one winning label. Its seed and
label reproduce it on the supplied grid. Coordinates are [x, y], top left
origin, with exclusive right and bottom bounds. Grid cells can have only one
winner. An interrupted outline suggests a possible overlap but cannot resolve
depth, attachment, support, ownership or numbers of items (D14, D24, D28,
D29, D69, D134). Shoe labels are retained without inferring anatomical sides.

All thresholds are development choices. Scores rank mask evidence only.
Zero means no such label in an adequately sampled projection (D37–39).
It never rules out a garment or accessory in the photograph.
"""

from collections import Counter
from itertools import groupby
from math import ceil, fsum


# Winning IDs, minimum area at 128 x 128, and the negative-evidence window
# (percent of visible foreground height, eligible alternative labels).
_BODY = (4, 5, 6, 7, 8, 12, 13)
_RULES = {
    "seg_hat": ((1,), 8, (0, 12, (2, 11))),
    "seg_eyewear": ((3,), 4, (4, 14, (11,))),
    "seg_upper": ((4,), 32, (20, 40, (7, 17))),
    "seg_skirt": ((5,), 24, (44, 64, _BODY)),
    "seg_pants": ((6,), 24, (44, 75, _BODY)),
    "seg_dress": ((7,), 40, (23, 62, _BODY)),
    "seg_belt": ((8,), 6, (34, 46, _BODY)),
    "seg_shoes": ((9, 10), 8, (90, 100, (12, 13))),
    "seg_bag": ((16,), 12, (25, 65, _BODY + (14, 15))),
    "seg_scarf": ((17,), 8, (12, 25, (2, 4, 7, 11))),
}
_BY_LABEL = {label: key for key, (labels, _, _) in _RULES.items() for label in labels}
_LOWER = ("seg_skirt", "seg_dress", "seg_pants")
_PAIR = "seg_upper_lower"
_CORE = 0.60
_MEAN = 0.75
_BOTH = {"seg_bag": (14, 15), "seg_shoes": (12, 13)}
_NAMES = {"seg_eyewear": "sunglasses", "seg_upper": "upper-clothes"}
_FRAMING = (
    "No foreground at frame edges. Require >=8 grid and source columns, >=16 source "
    "rows and >=16 rows of foreground height. In the top and bottom fifths of that "
    "height require >=2 rows each with >=2 cells at confidence >=0.75 of labels "
    "2/11 and 9/10/12/13 respectively. Use row centers."
)

DEFINITIONS = {
    key: (
        f"Foreground {_NAMES.get(key, key[4:])} mask, label {' or '.join(map(str, labels))}. "
        f"One 4-connected same-ID patch at confidence >= {_CORE}, "
        f"mean >= {_MEAN}, area >= max(4, ceil({area} * grid area / 16384)), "
        "containing a 2x2 block and spanning >=2 source pixels on both axes. "
        "Zero requires no such label and adequate framing. "
        f"{_FRAMING} In the [{lo},{hi})% band require >=2 rows and >=75% of rows "
        f"with >=2 cells of labels {','.join(map(str, alternatives))} at >= {_MEAN}."
        + (f" Require >=2 such cells each of labels {_BOTH[key][0]} and {_BOTH[key][1]}."
           if key in _BOTH else "")
    )
    for key, (labels, area, (lo, hi, alternatives)) in _RULES.items()
}
DEFINITIONS[_PAIR] = (
    "Supported upper-clothes patch above a supported skirt, pants or dress patch "
    "by mean row, with its bottom above the other's top by 0 to max(1, floor(6% "
    "of grid height)) intervening cells in >=2 columns and >=1/3 of the narrower "
    "box width. This is projected alignment only. Zero requires a supported "
    "negative for upper-clothes or for all three lower labels."
)


def _validate(frame):
    if type(frame) is not dict:
        raise ValueError("Expected a parsing frame")
    for key in ("width", "height", "source_width", "source_height"):
        if type(frame.get(key)) is not int or frame[key] <= 0:
            raise ValueError("Expected a positive integer " + key)
    w, h = frame["width"], frame["height"]
    for key in ("labels", "confidence", "rgb"):
        grid = frame.get(key)
        if (type(grid) is not list or len(grid) != h or
                any(type(row) is not list or len(row) != w for row in grid)):
            raise ValueError("Invalid grid dimensions for " + key)
    for row in frame["labels"]:
        if any(type(v) is not int or not 0 <= v <= 17 for v in row):
            raise ValueError("Invalid parsing label")
    for row in frame["confidence"]:
        if any(type(v) not in (int, float) or not 0 <= v <= 1 for v in row):
            raise ValueError("Expected finite confidence in [0, 1]")
    for row in frame["rgb"]:
        for pixel in row:
            if (type(pixel) is not list or len(pixel) != 3 or
                    any(type(v) is not int or not 0 <= v <= 255 for v in pixel)):
                raise ValueError("Expected an RGB byte triplet")


def _projection(frame):
    """Use an upright foreground only as a rough vertical reference."""
    rows = []
    clipped = False
    for labels, scores in zip(frame["labels"], frame["confidence"]):
        rows.append(Counter(v for v, p in zip(labels, scores) if v and p >= _MEAN))
        if labels[0] or labels[-1]:
            clipped = True
    occupied = [i for i, row in enumerate(frame["labels"]) if any(row)]
    if not occupied:
        return {}, "no foreground"
    start, end = occupied[0], occupied[-1] + 1
    if clipped or not start or end == len(rows):
        return {}, "foreground touches frame edge"
    span = end - start
    if (min(span, frame["source_height"]) < 16 or
            min(frame["width"], frame["source_width"]) < 8):
        return {}, "projection under 16 rows or 8 columns"
    bands = {y: 100 * (y - start + 0.5) / span for y in range(start, end)}
    for name, lo, hi, labels in (("head", 0, 20, (2, 11)), ("leg/foot", 80, 100, (9, 10, 12, 13))):
        if sum(lo <= t < hi and sum(rows[y][v] for v in labels) >= 2
               for y, t in bands.items()) < 2:
            return {}, "insufficient " + name + " anchor"
    return bands, rows


def _missing(key, bands, rows):
    if not bands:
        return "x", rows
    lo, hi, labels = _RULES[key][2]
    window = [rows[y] for y, t in bands.items() if lo <= t < hi]
    clear = sum(sum(row[v] for v in labels) >= 2 for row in window)
    adequate = len(window) >= 2 and 4 * clear >= 3 * len(window)
    if any(sum(row[v] for row in window) < 2 for v in _BOTH.get(key, ())):
        return "x", f"insufficient bilateral context in {lo}-{hi}% band"
    return ("0" if adequate else "x"), f"{clear}/{len(window)} supported rows in {lo}-{hi}% band"


def _regions(points, bands):
    # Coarse projection only. A bag in a thigh-height band need not be held
    # there, nor is a skirt assumed to cover an unseen waist.
    if not bands:
        return []
    zones = ((15, "head"), (20, "neck"), (35, "torso"), (43, "waist"),
             (52, "hip"), (66, "thigh"), (73, "knee"), (91, "lower_leg"), (100, "foot"))
    counts = Counter(next(zone for bound, zone in zones if bands[y] < bound)
                     for x, y in points)
    return [zone for _, zone in zones if counts[zone] >= max(2, len(points) / 10)]


def _patches(frame):
    """Flood-fill individual labels. Weak pixels cannot bridge two patches."""
    labels, confidence = frame["labels"], frame["confidence"]
    w, h = frame["width"], frame["height"]
    visited = [bytearray(w) for _ in range(h)]
    for y, row in enumerate(labels):
        for x, label in enumerate(row):
            if label not in _BY_LABEL or visited[y][x] or confidence[y][x] < _CORE:
                continue
            points = [(x, y)]
            visited[y][x] = 1
            boundary = Counter()
            for a, b in points:
                for i, j in ((a - 1, b), (a + 1, b), (a, b - 1), (a, b + 1)):
                    if not (0 <= i < w and 0 <= j < h):
                        boundary["frame"] += 1
                    elif labels[j][i] == 0:
                        boundary["background"] += 1
                    elif confidence[j][i] < _CORE:
                        boundary["weak"] += 1
                    elif labels[j][i] != label:
                        boundary["other_label"] += 1
                    elif not visited[j][i]:
                        visited[j][i] = 1
                        points.append((i, j))
            yield label, points, dict(boundary)


def _candidate(frame, points, minimum):
    xs, ys = zip(*points)
    box = [min(xs), min(ys), max(xs) + 1, max(ys) + 1]
    average = fsum(frame["confidence"][y][x] for x, y in points) / len(points)
    if len(points) < minimum:
        return None, f"area {len(points)} < {minimum}"
    if average < _MEAN:
        return None, f"mean {average} below {_MEAN}"
    if ((box[2] - box[0]) * frame["source_width"] < 2 * frame["width"] or
            (box[3] - box[1]) * frame["source_height"] < 2 * frame["height"]):
        return None, "under two source pixels on an axis"
    mask = set(points)
    if not any((x + 1, y) in mask and (x, y + 1) in mask and (x + 1, y + 1) in mask
               for x, y in points):
        return None, "no solid 2x2 block"
    return (box, average, sum(ys) / len(points)), None


def _components(frame, bands):
    w, h = frame["width"], frame["height"]
    grid = [[None] * w for _ in range(h)]
    components = []
    rejected = {}
    for label, points, boundary in _patches(frame):
        key = _BY_LABEL[label]
        minimum = max(4, ceil(w * h * _RULES[key][1] / 16384))
        accepted, reason = _candidate(frame, points, minimum)
        if not accepted:
            if key not in rejected or len(points) > rejected[key][0]:
                rejected[key] = (len(points), reason)
            continue
        box, average, mean_y = accepted
        x0, y0 = points[0]
        identifier = f"{key}_{x0}_{y0}"
        for x, y in points:
            grid[y][x] = identifier
        quality = dict(mean_confidence=average, minimum_area=minimum,
                       touches_frame=bool(boundary.get("frame")))
        cue = f"Label {label}, {len(points)} connected cells, mean {average:.3f}, box {box}"
        components.append(dict(id=identifier, kind=key, label=label, features=[key],
                               regions=_regions(points, bands), cue=cue, seed=[x0, y0],
                               bbox=box, area=len(points), mean_y=mean_y, quality=quality,
                               boundary_edges=boundary))
    return components, grid, rejected


def _relations(grid, components):
    """Measure contacts and interleaving independently of box intersection."""
    by_id = {c["id"]: c for c in components}
    contacts, interrupted, aligned = Counter(), Counter(), Counter()
    gap = max(1, len(grid) * 6 // 100)
    for vertical, lines in ((False, grid), (True, zip(*grid))):
        for line in lines:
            runs = [name for name, _ in groupby(line)]
            for a, b in zip(runs, runs[1:]):
                if a and b:
                    contacts[tuple(sorted((a, b)))] += 1
            # A-B-A without any intervening unlabeled cells. Count each
            # scan line once per pair, even if the pattern repeats.
            interrupted.update({tuple(sorted((a, b))) for a, b, c in
                                zip(runs, runs[1:], runs[2:]) if a and b and a == c})
            if vertical:
                bottoms, tops = {}, {}
                for y, name in enumerate(line):
                    if name and by_id[name]["kind"] == "seg_upper":
                        bottoms[name] = y
                    elif name and by_id[name]["kind"] in _LOWER:
                        tops.setdefault(name, y)
                for a, bottom in bottoms.items():
                    for b, top in tops.items():
                        if 0 <= top - bottom - 1 <= gap:
                            aligned[a, b] += 1

    result = []
    for (a, b), count in sorted(contacts.items()):
        result.append(dict(kind="borders", subject=a, target=b, features=[],
                           edges=count, cue=f"{count} shared grid edges"))
        n = interrupted[a, b]
        if n >= 2:
            result.append(dict(kind="possible_overlap", subject=a, target=b, features=[],
                               lines=n, cue=f"Interleaved masks on {n} scan lines, depth unresolved"))

    for (a, b), count in sorted(aligned.items()):
        upper, lower = by_id[a], by_id[b]
        width = min(c["bbox"][2] - c["bbox"][0] for c in (upper, lower))
        if upper["mean_y"] >= lower["mean_y"] or count < max(2, width / 3):
            continue
        places = sorted(set(upper["regions"] + lower["regions"]))
        score = min(c["quality"]["mean_confidence"] for c in (upper, lower))
        result.append(dict(kind="above", subject=a, target=b, features=[_PAIR],
                           columns=count, regions=places, score=score,
                           cue=f"{a} above {b} in {count}/{width} columns, gap <= {gap}"))
    return result


def _pair_result(tests, relations):
    links = [r for r in relations if _PAIR in r["features"]]
    if links:
        best = max(links, key=lambda r: r["score"])
        return "1", best["cue"], best["score"], sorted({z for r in links for z in r["regions"]})
    if tests["seg_upper"] == "0" or all(tests[k] == "0" for k in _LOWER):
        return "0", "No upper or no lower mask in its supported window", 0.0, []
    if tests["seg_upper"] == "x" or all(tests[k] == "x" for k in _LOWER):
        return "x", "Insufficient upper or lower mask evidence", None, []
    if tests["seg_upper"] == "1" and any(tests[k] == "1" for k in _LOWER):
        return "?", "Both masks supported but no pair meets vertical alignment limits", None, []
    return "?", "No supported pair, unresolved class evidence", None, []


def _cohort(tests, counts, components, labels):
    """Require a lower-reaching patch. Do not promote a tiny high patch into
    a whole-frame grouping or equate the mask with leg division (D09–11).
    """
    if all(tests[k] == "0" for k in _LOWER):
        return "other", "All three lower mask tests have supported negatives"
    if counts[6] and (counts[5] or counts[7]):
        return "uncertain", "Both pants and skirt/dress labels, including weak cells"
    occupied = [y for y, row in enumerate(labels) if any(row)]
    for c in components:
        if c["kind"] not in _LOWER:
            continue
        span = occupied[-1] + 1 - occupied[0]
        bottom = c["bbox"][3]
        extent = bottom - c["bbox"][1]
        if 8 * extent >= span and 2 * (bottom - occupied[0]) > span:
            group = "trouser" if c["label"] == 6 else "skirt/dress"
            return group, f"{c['id']} reaches lower half and spans {extent}/{span} rows"
    return "uncertain", "No supported lower-half patch spanning 1/8 of foreground height"


def analyze(frame):
    """Return JSON-ready proposals. Scores use the strongest accepted mean,
    the weaker participant mean for each pair, zero for a supported negative
    and None for an open test. No user records or previous views are needed.
    """
    _validate(frame)
    bands, context = _projection(frame)
    components, grid, rejected = _components(frame, bands)
    relations = _relations(grid, components)
    counts = Counter(v for row in frame["labels"] for v in row)
    tests, cues, scores, regions = {}, {}, {}, {}
    for key, (labels, _, _) in _RULES.items():
        patches = [c for c in components if c["kind"] == key]
        total = sum(counts[v] for v in labels)
        if patches:
            best = max(patches, key=lambda c: c["quality"]["mean_confidence"])
            tests[key] = "1"
            cues[key] = best["cue"]
            scores[key] = best["quality"]["mean_confidence"]
            places = sorted({zone for c in patches for zone in c["regions"]})
            if places:
                regions[key] = places
        elif key in rejected:
            tests[key] = "?"
            cues[key] = f"{total} labeled cells, largest candidate failed on {rejected[key][1]}"
            scores[key] = None
        elif total:
            tests[key] = "x"
            cues[key] = f"All {total} labeled cells below {_CORE}"
            scores[key] = None
        else:
            code, reason = _missing(key, bands, context)
            tests[key] = code
            cues[key] = "No labeled cells, " + reason
            scores[key] = 0.0 if code == "0" else None
    tests[_PAIR], cues[_PAIR], scores[_PAIR], places = _pair_result(tests, relations)
    if places:
        regions[_PAIR] = places
    lower, lower_cue = _cohort(tests, counts, components, frame["labels"])
    return dict(tests=tests, cues=cues, scores=scores, regions=regions,
                components=components, relations=relations, lower=lower, lower_cue=lower_cue)
