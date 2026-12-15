"""Exploratory clothing-grid signals for one still (D37–38, D87, D100–113, D118).

All distances use D65 OKLab from encoded sRGB. Coordinates and inclusive
boxes refer to the supplied grid. These fixed development thresholds have
no calibration. They apply only to retained pixels, never to hidden parts,
physical surfaces, textile processes, or perceived color under other light.
"""

from collections import Counter, defaultdict
from itertools import combinations
from math import atan2, ceil, degrees, dist, fsum, hypot
from statistics import median

from runway_core.surfaces.color import oklab


_CLOTHES = {4: "upper", 5: "skirt", 6: "pants", 7: "dress"}
_NEIGHBORS = tuple((i, j) for i in (-1, 0, 1) for j in (-1, 0, 1) if i or j)
_MASK = ("Use >=48 interiors of 3x3 windows of one clothing class (4–7) with "
         "confidence >=0.60 throughout, without grid upsampling. Distances in "
         "sRGB-derived OKLab and grid cells. Connectivity includes diagonals. ")

DEFINITIONS = {
    "surface_hue_echo": _MASK + (
        "Connect confident clothing with L>=0.18, C>=0.025 and neighbor hue gap "
        "<=30 degrees before inset. Two patches must have interior mean hues within "
        "25 degrees, mean-vector chroma >=0.04 and >=90% of mean C, centers >=5 apart "
        "and >=max(6,0.5% of interior) cells each including a 2x2 block. Require "
        "different majority classes or a shared clothing field with >=2 abrupt "
        "edges per patch differing by >=0.10 from two cells beyond each edge."),
    "surface_light_dark": _MASK + (
        "Largest connected L<=0.42 and L>=0.76 patches each cover >=10% of interior "
        "and >=12 cells including a 3x3 block. Require distinct classes or "
        "a transition within three cells on >=3 parallel lines. Lighting can contribute."),
    "surface_repeat": _MASK + (
        "In contiguous horizontal or vertical runs of 2x2 mean colors, a 4–12 cell "
        "lag repeats three cycles on >=5 lines of one class with origins in a "
        "2 by 4 lag window along and across the scan axis. Require contrast "
        ">=0.12 at half-lag, both phases within 0.055 of the first cycle and "
        "mean error <=0.05 over each return. Report shortest supported lag. Folds can repeat."),
    "surface_fine_texture": _MASK + (
        "At >=8 and >=10% of >=36 eligible 2x2 means, opposing flanks two cells "
        "away agree within 0.07 and differ from the center by >=0.09 on both "
        "axes. Fine image variation can include lighting and sampling artifacts."),
    "surface_spots": _MASK + (
        "In >=36 eligible windows, >=3 disconnected sets of 2x2 centers with all "
        "cells within 0.065 of their mean, and eight flanks two cells away "
        "within 0.08 of their mean and >=0.18 from the center. Glints can qualify."),
}


def _validate(frame):
    if type(frame) is not dict or any(
            type(frame.get(k)) is not int or frame[k] < 1
            for k in ("width", "height", "source_width", "source_height")):
        raise ValueError("Expected frame with positive integer grid and source dimensions")
    for name in ("labels", "rgb", "confidence"):
        grid = frame.get(name)
        if (type(grid) is not list or len(grid) != frame["height"]
                or any(type(row) is not list or len(row) != frame["width"] for row in grid)):
            raise ValueError("Incorrect grid shape for " + name)
    for row in frame["labels"]:
        if any(type(v) is not int or not 0 <= v <= 17 for v in row):
            raise ValueError("Expected integer labels in 0..17")
    for row in frame["confidence"]:
        if any(type(v) not in (float, int) or not 0 <= v <= 1 for v in row):
            raise ValueError("Expected finite confidence in 0..1")
    for row in frame["rgb"]:
        for pixel in row:
            if (type(pixel) is not list or len(pixel) != 3
                    or any(type(c) is not int or not 0 <= c <= 255 for c in pixel)):
                raise ValueError("Expected three 8-bit sRGB integers per cell")


def _sample(frame):
    labels, confidence, rgb = frame["labels"], frame["confidence"], frame["rgb"]
    count = 0
    mask = {}
    for y, row in enumerate(labels):
        for x, label in enumerate(row):
            if label in _CLOTHES:
                count += 1
                if confidence[y][x] >= .60:
                    mask[x, y] = label
    # Keep the pre-inset mask for connectivity. A thin bridge or label seam
    # must not divide one continuous color into two independent occurrences.
    colors = {p: oklab(rgb[p[1]][p[0]]) for p in mask}
    inside = {p: colors[p] for p, label in mask.items()
              if all(mask.get((p[0]+i, p[1]+j)) == label for i, j in _NEIGHBORS)}
    return count, mask, colors, inside


def _components(points, linked=None):
    """Eight-connected sets, seeded in input order."""
    remaining = set(points)
    for start in points:
        if start not in remaining:
            continue
        stack = [start]
        part = set()
        remaining.remove(start)
        while stack:
            x, y = p = stack.pop()
            part.add(p)
            for i, j in _NEIGHBORS:
                q = (x+i, y+j)
                if q in remaining and (linked is None or linked(p, q)):
                    remaining.remove(q)
                    stack.append(q)
        yield part


def _square(points, side):
    return any(all((x+i, y+j) in points for i in range(side) for j in range(side))
               for x, y in points)


def _mean(values):
    return tuple(fsum(channel)/len(values) for channel in zip(*values))


def _summary(points, mask, inside):
    xs, ys = zip(*points)
    labs = [inside[p] for p in points]
    l, a, b = _mean(labs)
    chroma = hypot(a, b)
    mean_chroma = fsum(hypot(u, v) for _, u, v in labs)/len(labs)
    stable = chroma >= max(.04, .9*mean_chroma)
    labels = Counter(mask[p] for p in points)
    label = min(labels, key=lambda k: (-labels[k], k))
    return {
        "class": _CLOTHES[label], "cells": len(points),
        "box": [min(xs), min(ys), max(xs), max(ys)],
        "center": [sum(xs)/len(xs), sum(ys)/len(ys)],
        "mean_oklab": [l, a, b], "median_L": median(v[0] for v in labs),
        "chroma": chroma, "mean_chroma": mean_chroma,
        "hue_deg": degrees(atan2(b, a)) % 360 if stable else None,
    }


def _angle(a, b):
    return abs((a-b+180) % 360-180)


def _has_edge(points, inside):
    """Reject gradual shading and cuts only one cell wide."""
    hits = 0
    for x, y in points:
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q, r = (x+dx, y+dy), (x+2*dx, y+2*dy)
            if q in points or r in points or q not in inside or r not in inside:
                continue
            if min(dist(inside[x, y], inside[q]), dist(inside[x, y], inside[r])) >= .10:
                hits += 1
                if hits >= 2:
                    return True
                break
    return False


def _hue(mask, colors, inside):
    if not _square(inside, 2):
        return "x", None, "No 2x2 interior for a chromatic patch.", {}
    hues = {p: degrees(atan2(b, a)) for p, (l, a, b) in colors.items()
            if l >= .18 and hypot(a, b) >= .025}
    islands = {p: i for i, part in enumerate(_components(mask)) for p in part}
    minimum = max(6, ceil(.005*len(inside)))
    patches = []
    weak = 0
    for part in _components(hues, lambda p, q: _angle(hues[p], hues[q]) <= 30):
        pts = part.intersection(inside)
        if len(pts) < minimum or not _square(pts, 2):
            continue
        color = _summary(pts, mask, inside)
        # Discard wandering hue gradients and weak chroma before comparing angles.
        if color["hue_deg"] is None:
            weak += 1
            continue
        color["abrupt_edge"] = _has_edge(pts, inside)
        patches.append((islands[min(pts)], color))
    best = None
    for (i, a), (j, b) in combinations(patches, 2):
        angle = _angle(a["hue_deg"], b["hue_deg"])
        if angle > 40 or dist(a["center"], b["center"]) < 5:
            continue
        separated = (a["class"] != b["class"]
                     or (i == j and a["abrupt_edge"] and b["abrupt_edge"]))
        score = (1-angle/60) * (1 if separated else .4)
        if best is None or score > best[0]:
            best = score, separated, angle, a, b
    info = dict(strong_patches=len(patches), weak_patches=weak, minimum_cells=minimum)
    if best is None:
        code = "?" if weak and len(patches)+weak >= 2 else "0"
        return code, 0., (f"{len(patches)} stable, {weak} weak or mixed chromatic patches. "
                          "No resolved separated pair."), info
    score, separated, angle, a, b = best
    info.update(pair=[a, b], separation_deg=angle)
    code = "1" if separated and angle <= 25 else "?"
    note = "Lighting can shift hue." if separated else "Occlusion or shading may split one field."
    return code, score, (f"{a['cells']} and {b['cells']} cells, {angle:.1f}° apart. " + note), info


def _tone(mask, inside):
    if not _square(inside, 3):
        return "x", None, "No 3x3 interior for a broad light or dark patch.", {}
    minimum = max(12, ceil(.10*len(inside)))
    patches = []
    for condition in (lambda l: l <= .42, lambda l: l >= .76):
        points = [p for p, lab in inside.items() if condition(lab[0])]
        patches.append(max((part for part in _components(points) if _square(part, 3)),
                           key=len, default=set()))
    dark, light = patches
    info = dict(minimum_cells=minimum, dark_cells=len(dark), light_cells=len(light))
    cue = f"{len(dark)} dark and {len(light)} light cells in thick patches of {len(inside)}."
    ratio = min(len(dark), len(light))/minimum
    if ratio < .5:
        return "0", ratio/2, cue, info
    a, b = (_summary(p, mask, inside) for p in patches)
    # A broad illumination ramp has two extremes but no sharp transition.
    lines = [set(), set()]
    for x, y in dark:
        for axis, (dx, dy) in enumerate(((1, 0), (0, 1))):
            for sign in (-1, 1):
                for step in range(1, 4):
                    q = x+sign*dx*step, y+sign*dy*step
                    if q not in inside:
                        break
                    if q in light:
                        lines[axis].add(y if axis == 0 else x)
                        break
    sharp = max(map(len, lines))
    info.update(pair=[a, b], transition_lines=sharp, delta_L=b["median_L"]-a["median_L"])
    resolved = sharp >= 3 or a["class"] != b["class"]
    score = min(1., ratio)*(.9 if resolved else .45)
    return ("1" if ratio >= 1 and resolved else "?"), score, (
        cue + f" {sharp} abrupt lines. Shading possible."), info


def _blocks(inside):
    """Average 2x2 before testing fine-scale signals. Flag collapsed detail."""
    means = {}
    spread = {}
    for x, y in inside:
        if (x+1, y) in inside and (x, y+1) in inside and (x+1, y+1) in inside:
            cells = [inside[x+i, y+j] for i in range(2) for j in range(2)]
            center = means[x, y] = _mean(cells)
            spread[x, y] = max(dist(c, center) for c in cells)
    # Alternating one-cell colors can cancel in every overlapping block.
    collapsed = sum(d >= .10 and any(
        dist(inside[x, y], inside[x+i, y+j]) >= .10
        and (x+i, y+j) in means and (x-i, y-j) in means and
        max(dist(means[x+i, y+j], means[x, y]), dist(means[x-i, y-j], means[x, y])) < .03
        and min(spread[x+i, y+j], spread[x-i, y-j]) >= .10
        for i, j in ((1, 0), (0, 1))) for (x, y), d in spread.items())
    return means, spread, collapsed


def _repeat(mask, blocks):
    # Test each contiguous run separately. Neither background nor a missing
    # segment can create a return across the break.
    candidates = defaultdict(set)
    origins = {}
    opportunities = defaultdict(set)
    for axis, (dx, dy) in (("horizontal", (1, 0)), ("vertical", (0, 1))):
        for x, y in blocks:
            if (x-dx, y-dy) in blocks:
                continue
            run = []
            while (x+dx*len(run), y+dy*len(run)) in blocks:
                run.append(blocks[x+dx*len(run), y+dy*len(run)])
            for lag in range(4, 13):
                half = lag//2
                count = len(run)-3*lag+1
                if count <= 0:
                    break
                key = (axis, lag, mask[x, y])
                line = y if dx else x
                opportunities[key].add(line)
                matched = None
                for i in range(count):
                    along = ((x if dx else y)+i)//lag
                    if along == matched:
                        continue
                    a, b = run[i], run[i+half]
                    if dist(a, b) < .12:
                        continue
                    residual = 0.
                    for j in (i+lag, i+2*lag):
                        c, d = run[j], run[j+half]
                        residual = max(residual, dist(a, c), dist(b, d))
                        if residual > .055 or dist(c, d) < .12:
                            break
                        if sum(dist(run[i+t], run[j+t]) for t in range(lag)) > .05*lag:
                            break
                    else:
                        # Overlapping windows avoid pooling chance matches at
                        # unrelated positions while allowing moderate offsets.
                        matched = along
                        across = line//(2*lag)
                        for u in (along-1, along):
                            for v in (across-1, across):
                                window = key + (u, v)
                                candidates[window].add(line)
                                origins.setdefault(window, ([x+dx*i, y+dy*i], residual))
    longest = max((k[1] for k, lines in opportunities.items() if len(lines) >= 5), default=0)
    info = dict(longest_testable_lag=longest)
    if not longest:
        return "x", None, "Too few continuous lines for three cycles at lag 4.", info
    if not candidates:
        return "0", 0., f"No three-cycle return on tested axes at lags 4–{longest}.", info
    supported = sorted({k[1] for k, lines in candidates.items() if len(lines) >= 5})
    info["supported_lags"] = supported
    eligible = (k for k in candidates if not supported or k[1] == supported[0])
    key = max(eligible, key=lambda k: (len(candidates[k]), -k[1]))
    axis, lag, label = key[:3]
    lines = len(candidates[key])
    origin, residual = origins[key]
    info.update(axis=axis, lag=lag, lines=lines, first_origin=origin,
                first_residual=residual, clothing_class=_CLOTHES[label])
    unit = "line" if lines == 1 else "lines"
    return ("1" if lines >= 5 else "?"), min(1., lines/6), (
        f"{axis.capitalize()} lag {lag} on {lines} {unit}. Folds or grid sampling can repeat."), info


def _details(blocks, spread):
    hits, samples, full = 0, 0, 0
    examples = []
    spots = []
    for p, center in blocks.items():
        x, y = p
        neighbors = [(x-2, y), (x+2, y), (x, y-2), (x, y+2)]
        if not all(q in blocks for q in neighbors):
            continue
        samples += 1
        corners = [(x+i, y+j) for i in (-2, 2) for j in (-2, 2)]
        surrounded = all(q in blocks for q in corners)
        full += int(surrounded)
        flanks = [blocks[q] for q in neighbors]
        contrast = min(dist(c, center) for c in flanks)
        if contrast < .09:
            continue
        if dist(*flanks[:2]) <= .07 and dist(*flanks[2:]) <= .07:
            hits += 1
            if len(examples) < 5:
                examples.append(list(p))
        if surrounded and contrast >= .18 and spread[p] <= .065:
            ring = flanks + [blocks[q] for q in corners]
            ground = _mean(ring)
            if all(dist(c, ground) <= .08 and dist(c, center) >= .18 for c in ring):
                spots.append(p)
    groups = list(_components(spots))
    count = len(groups)
    texture = dict(samples=samples, hits=hits, examples=examples)
    points = dict(samples=full, groups=count, examples=[list(min(c)) for c in groups[:5]])
    spot_result = (("1" if count >= 3 else "?" if count else "0"), min(1., count/4),
                   f"{count} compact contrast groups in {full} windows. Glints possible.", points)
    if full < 36:
        spot_result = "x", None, f"Only {full} complete surroundings. Need 36.", points
    if samples < 36:
        cue = f"Only {samples} eligible two-axis windows. Need 36."
        return ("x", None, cue, texture), spot_result
    strength = hits/max(8, .1*samples)
    return (
        ("1" if strength >= 1 else "?" if strength >= .5 else "0",
         min(1., strength*.8), f"{hits}/{samples} two-axis reversals at 2 cells. "
         "Fine detail can alias.", texture),
        spot_result,
    )


def analyze(frame):
    """Return scoped suggestions and projected measurements without mutating frame.

    Class boxes and measured patch coordinates localize the evidence. Class
    labels alone cannot establish anatomical landmarks or physical identity.
    """
    _validate(frame)
    count, mask, colors, inside = _sample(frame)
    by_class = defaultdict(list)
    for p in inside:
        by_class[mask[p]].append(p)
    diagnostics = {
        "clothing_cells": count, "confident_cells": len(mask), "interior_cells": len(inside),
        "grid": [frame["width"], frame["height"]],
        "source": [frame["source_width"], frame["source_height"]],
        "by_class": [],
        "endpoint_cells": sum(any(v in (0, 255) for v in frame["rgb"][y][x]) for x, y in inside),
    }
    for points in by_class.values():
        summary = _summary(points, mask, inside)
        x, y = min(points, key=lambda p: dist(inside[p], summary["mean_oklab"]))
        summary.update(nearest_xy=[x, y], nearest_rgb=list(frame["rgb"][y][x]))
        diagnostics["by_class"].append(summary)
    result = dict(tests={}, cues={}, scores={}, regions={}, diagnostics=diagnostics)
    upsampled = frame["width"] > frame["source_width"] or frame["height"] > frame["source_height"]
    if len(inside) < 48 or upsampled:
        reason = ("Source smaller than grid. Cell support unreliable." if upsampled else
                  f"Only {len(inside)} reliable clothing interiors from {count} cells. Need 48.")
        for name in DEFINITIONS:
            result["tests"][name] = "x"
            result["scores"][name] = None
            result["cues"][name] = reason
        return result

    blocks, spread, collapsed = _blocks(inside)
    diagnostics.update(blocks=len(blocks), collapsed_blocks=collapsed)
    texture, spots = _details(blocks, spread)
    measurements = {
        "surface_hue_echo": _hue(mask, colors, inside),
        "surface_light_dark": _tone(mask, inside),
        "surface_repeat": _repeat(mask, blocks),
        "surface_fine_texture": texture,
        "surface_spots": spots,
    }
    for name, (code, score, cue, info) in measurements.items():
        if code == "0" and (len(mask) < .80*count or len(inside) < .40*count):
            code, score = "x", None
            cue += f" Limited mask coverage ({len(inside)}/{count} interiors)."
        if (code == "0" and name in ("surface_repeat", "surface_fine_texture", "surface_spots")
                and collapsed >= max(6, .10*len(blocks))):
            code, score = "?", None
            cue += " One-cell variation unresolved."
        result["tests"][name] = code
        result["scores"][name] = None if score is None else round(score, 6)
        result["cues"][name] = cue
        diagnostics[name] = info
    return result
