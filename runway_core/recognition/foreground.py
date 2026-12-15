"""Conservative central foreground screen for single-look gallery photographs.

Semantic labels do not identify instances. Retain a large central connected
region of non-background pixels. Keep nearby detached details only when
they are within a small gap and do not form another clothing silhouette.
These are framing heuristics, not calibrated thresholds or tracking.
"""

from collections import Counter
from math import isfinite

from ..visual.adapters import digest


def _check(frame):
    w, h = frame.get("width"), frame.get("height")
    if any(type(n) is not int or n < 1 for n in (w, h, frame.get("source_width"),
                                                frame.get("source_height"))):
        raise ValueError("Invalid image or grid size")
    for key in ("labels", "confidence", "rgb"):
        grid = frame.get(key)
        if (not isinstance(grid, list) or len(grid) != h
                or any(not isinstance(row, list) or len(row) != w for row in grid)):
            raise ValueError("Invalid grid shape for " + key)
    for line in frame["labels"]:
        if any(type(v) is not int or not 0 <= v <= 17 for v in line):
            raise ValueError("Invalid segmentation label")
    for line in frame["confidence"]:
        if any(type(v) not in (int, float) or not isfinite(v) or not 0 <= v <= 1 for v in line):
            raise ValueError("Invalid segmentation score")
    for line in frame["rgb"]:
        if any(not isinstance(p, list) or len(p) != 3
               or any(type(n) is not int or not 0 <= n <= 255 for n in p) for p in line):
            raise ValueError("Invalid RGB sample")
    return w, h


def _islands(labels, accept):
    unseen = {(x, y) for y, line in enumerate(labels) for x, v in enumerate(line) if accept(v)}
    while unseen:
        stack = [unseen.pop()]
        group = []
        while stack:
            x, y = stack.pop()
            group.append((x, y))
            for i in (x - 1, x, x + 1):
                for j in (y - 1, y, y + 1):
                    if (i, j) in unseen:
                        unseen.remove((i, j))
                        stack.append((i, j))
        yield group


def _box(points):
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs) + 1, max(ys) + 1]


def select(frame):
    """Return a new masked frame and a trace, withholding ambiguous subjects."""
    w, h = _check(frame)
    labels = frame["labels"]
    islands = list(_islands(labels, bool))
    sizes = Counter(v for line in labels for v in line if v)
    candidates = []
    for points in islands:
        torso = [(x, y) for x, y in points if 4 <= labels[y][x] <= 7]
        if len(torso) < max(4, w * h * 0.015):
            continue
        left, top, right, bottom = _box(points)
        if bottom - top < 0.35 * h:
            continue
        center = sum(x + 0.5 for x, y in torso) / (w * len(torso))
        if abs(center - 0.5) <= 0.225:
            rank = len(torso) * (1 - abs(center - 0.5))
            candidates.append((rank, [left, top, right, bottom], points))
    candidates.sort(key=lambda c: (-c[0], c[1]))
    flags = []
    selected = set()
    if not candidates:
        flags.append("no_central_clothing")
    elif len(candidates) > 1 and candidates[1][0] >= 0.5 * candidates[0][0]:
        flags.append("competing_foregrounds")
    else:
        _, _, main = candidates[0]
        main_set = set(main)
        selected.update(main_set)
        # Limit reattachment to immediate neighbors of the main subject.
        # Never attach another clothing region or use a chain of fragments.
        radius = max(2, round(min(w, h) * 0.035))
        for points in islands:
            if points is main or any(labels[y][x] in (4, 5, 6, 7, 11) for x, y in points):
                continue
            if any((xx, yy) in main_set
                   for x, y in points for xx in range(x - radius, x + radius + 1)
                   for yy in range(y - radius, y + radius + 1)):
                selected.update(points)
        faces = [points for points in _islands(labels, lambda n: n == 11)
                 if len(points) >= max(4, w * h * 0.0015) and points[0] in selected]
        if len(faces) > 1:
            centers = [(sum(x for x, y in p) / len(p), sum(y for x, y in p) / len(p))
                       for p in faces]
            if any(abs(x - u) > w * 0.12 or abs(y - v) > h * 0.15
                   for x, y in centers for u, v in centers):
                flags.append("multiple_face_regions")
        if flags:
            selected.clear()
    counts = Counter(labels[y][x] for x, y in selected)
    detached = []
    for points in islands:
        if points[0] in selected or len(points) < 4:
            continue
        for label, count in Counter(labels[y][x] for x, y in points).items():
            if count < 4:
                continue
            pixels = [(x, y) for x, y in points if labels[y][x] == label]
            mean = sum(frame["confidence"][y][x] for x, y in pixels) / count
            detached.append(dict(label=label, cells=count, box=_box(pixels), mean=round(mean, 6)))
    masked = dict(frame)
    for key in ("labels", "confidence"):
        masked[key] = [[cell if (x, y) in selected else 0 for x, cell in enumerate(line)]
                       for y, line in enumerate(frame[key])]
    trace = dict(usable=bool(selected), reasons=flags, components=len(islands),
                 candidates=[b for _, b, _ in candidates], retained=len(selected),
                 dropped=sum(sizes.values()) - len(selected), grid=[w, h],
                 source=[frame["source_width"], frame["source_height"]],
                 box=_box(selected) if selected else None,
                 detached=sorted(detached, key=lambda r: (r["label"], r["box"])),
                 retained_labels={str(k): v for k, v in counts.items()},
                 dropped_labels={str(k): v for k, v in (sizes - counts).items()},
                 mask_sha256=digest(masked["labels"]))
    return masked, trace


_DETACHED = {
    "seg_hat": (1,), "seg_eyewear": (3,), "seg_upper": (4,), "seg_skirt": (5,),
    "seg_pants": (6,), "seg_dress": (7,), "seg_belt": (8,), "seg_shoes": (9, 10),
    "seg_bag": (16,), "seg_scarf": (17,), "seg_upper_lower": (4, 5, 6, 7),
}


def withhold(trace, tests):
    """Don't assert a scoped negative if another viable patch lost its owner.

    The smallest possible supported garment patch has four cells. Never
    attribute the excluded area to this subject merely because it is nearby.
    """
    if not trace["usable"]:
        return {k: "No unambiguous central foreground." for k in tests}
    excluded = trace["dropped_labels"]
    result = {}
    for name, labels in _DETACHED.items():
        count = sum(excluded.get(str(label), 0) for label in labels)
        if count >= 4 and tests.get(name) == "0":
            result[name] = f"{count} matching grid cells outside the selected foreground. Check ownership."
    return result
