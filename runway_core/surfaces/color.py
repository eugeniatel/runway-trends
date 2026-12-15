"""D97–D114. Encoded sRGB still samples, never dye or physical measurements.

All coordinates have an upper-left origin. No white-balance correction, color
naming thresholds, inferred lighting model or assumed video decoding. Field
classification, comparability and hue stability require explicit judgments.
"""

from collections import Counter
from math import atan2, degrees, dist, fsum, hypot
from statistics import median

from ..observations.storage import token
from ._common import array, flag, number, obj, require, text
from .area import _domain, _mask


def oklab(rgb):
    """sRGB transfer to linear RGB, then D65 OKLab (L in 0..1), v1."""
    array(rgb, 3)
    require(all(0 <= number(x) <= 255 for x in rgb), "Expected RGB channels in 0..255")
    r, g, b = [v / 12.92 if v <= .04045 else ((v + .055) / 1.055)**2.4
               for v in (x / 255 for x in rgb)]
    if r == g == b:
        return [r**(1/3), 0., 0.]  # avoid assigning a spurious hue from matrix rounding
    l = (.4122214708*r + .5363325363*g + .0514459929*b)**(1/3)
    m = (.2119034982*r + .6806995451*g + .1073969566*b)**(1/3)
    s = (.0883024619*r + .2817188376*g + .6299787005*b)**(1/3)
    return [.2104542553*l + .7936177850*m - .0040720468*s,
            1.9779984951*l - 2.4285922050*m + .4505937099*s,
            .0259040371*l + .7827717662*m - .8086757660*s]


def _lch(lab, hue_supported):
    lightness, a, b = lab
    chroma = hypot(a, b)
    return [lightness, chroma, degrees(atan2(b, a)) % 360 if hue_supported and chroma else None]


def hue_distance(first, second):
    """OKLCH circular separation in degrees. None denotes an unstable hue."""
    if first is None or second is None:
        return None
    d = abs(number(first) - number(second)) % 360
    return min(d, 360-d)


def _source(source):
    obj(source, ("event_id", "appearance_id", "view_id", "state_id", "match_revision", "profile",
                 "illumination", "setup", "processing", "projection"))
    token(source["match_revision"])
    text(*(v for k, v in source.items() if k != "match_revision"))
    require(source["profile"] in ("sRGB", "assumed_sRGB", "unknown"), "Unsupported source profile")


def _summary(colors, *, converted, hue):
    if not colors:
        return None
    mid = [median(c) for c in zip(*colors)]
    counts = Counter(tuple(c) for c in colors)
    result = dict(pixels=len(colors), median_rgb=mid,
                  histogram=[dict(rgb=list(k), count=v) for k, v in sorted(counts.items())])
    if converted:
        lab = oklab(mid)
        labs = {k: oklab(list(k)) for k in counts}
        observed = min(labs, key=lambda k: (dist(labs[k], lab), k))
        result.update(oklab=lab, oklch=_lch(lab, hue), nearest_observed=list(observed),
                      mean_chroma=fsum(hypot(a, b)*counts[k] for k, (_, a, b) in labs.items()) / len(colors))
    return result


def sample_region(pixels, mask, *, source, region_id, reflections, shadows, mixed, stable, hue_supported):
    """Return samples and flags for one visible region, retaining all glints.

    Stable pixels are nominated explicitly. Their separate candidate summary
    excludes flagged effects and channel endpoints (possible clipping). Even
    an exact zero or 255 need not prove clipping. Unknown encoding keeps RGB
    only. Explicit assumed sRGB supports exploratory conversion only.
    """
    text(region_id)
    flag(hue_supported)
    _source(source)
    selected, shape = _domain(mask)
    for row in array(pixels, shape[0]):
        for rgb in array(row, shape[1]):
            require(all(type(v) is int and 0 <= v <= 255 for v in array(rgb, 3)), "Use 8-bit RGB arrays")
    categories = {k: _mask(m, shape) & selected for k, m in
                  (("reflections", reflections), ("shadows", shadows), ("mixed", mixed), ("stable", stable))}
    values = {(x, y): pixels[y][x] for x, y in sorted(selected, key=lambda p: (p[1], p[0]))}
    endpoints = {p for p, rgb in values.items() if 0 in rgb or 255 in rgb}
    clipped = {str(v): [sum(rgb[i] == v for rgb in values.values()) for i in range(3)] for v in (0, 255)}
    clean = categories["stable"] - endpoints - categories["reflections"] - categories["shadows"] - categories["mixed"]
    managed = source["profile"] != "unknown"
    summaries = {}
    for name, points in dict(categories, observed=selected, candidate=clean).items():
        summaries[name] = _summary([rgb for p, rgb in values.items() if p in points], converted=managed,
                                   hue=hue_supported and not (points & endpoints))
    return dict(source=source, region_id=region_id, shape=list(shape), samples=[
        dict(x=p[0], y=p[1], rgb=rgb, flags=[k for k, group in categories.items() if p in group])
        for p, rgb in values.items()], endpoints=clipped, possible_clipping=len(endpoints),
        conversion="sRGB to OKLab D65 v1, encoded channel medians" if managed else None,
        summaries=summaries)


def contrast(first, second, *, comparable, mode="candidate"):
    """Signed second minus first. No equivalence or perceived-contrast decision."""
    flag(comparable)
    require(mode in ("candidate", "observed"), "Choose observed or candidate measurements")
    reasons = []
    for entry in (first, second):
        require(isinstance(entry, dict) and isinstance(entry.get("summaries"), dict), "Expected sample_region output")
        _source(entry.get("source"))
        if not entry["summaries"].get(mode):
            reasons.append("No usable " + mode + " pixels")
    a, b = first["source"], second["source"]
    if not comparable:
        reasons.append("Comparison unsupported")
    if a["profile"] != "sRGB" or b["profile"] != "sRGB":
        reasons.append("Unverified color profile")
    for k in ("setup", "processing", "illumination", "projection"):
        if a[k] != b[k] or a[k] == "unknown":
            reasons.append("Unmatched or unknown " + k)
    if a["event_id"] == b["event_id"] and a["view_id"] == b["view_id"]:
        require(all(a[k] == b[k] for k in ("appearance_id", "state_id", "match_revision")),
                "Incompatible subject, state or revision for the same view")
    result = dict(mode=mode, participants=[dict(region_id=s["region_id"], source=s["source"])
                                          for s in (first, second)],
                  limits=sorted(set(reasons)), difference=None)
    if not reasons:
        u, v = first["summaries"][mode], second["summaries"][mode]
        l1, c1, h1 = u["oklch"]
        l2, c2, h2 = v["oklch"]
        angle = hue_distance(h1, h2)
        result["difference"] = dict(delta_lightness=l2-l1, delta_chroma=c2-c1,
                                    distance_ok=dist(u["oklab"], v["oklab"]), hue_degrees=angle,
                                    opposition_error=None if angle is None else 180-angle)
        if mode == "observed" and (first["possible_clipping"] or second["possible_clipping"]):
            result["limits"].append("Channel endpoints limit fine distinctions in the recorded appearance")
    return result


def boundary_bands(left, right, *, width, inset=1):
    """D108. Four-connected interior bands at a shared projected boundary.

    Skip the edge pixels by default. Repeat for other widths before relying
    on a local contrast. Disconnected regions have empty boundary bands.
    """
    a, shape = _domain(left)
    b = _mask(right, shape)
    require(not a & b and type(width) is int and width > 0 and type(inset) is int and inset >= 0,
            "Need disjoint regions and valid band dimensions")

    def adjacent(points):
        for x, y in points:
            yield from ((x-1, y), (x+1, y), (x, y-1), (x, y+1))

    def band(region, neighbor):
        strip = region & set(adjacent(neighbor))
        visited, inside = set(), set()
        for i in range(width + inset):
            if not strip:
                break
            if i >= inset:
                inside.update(strip)
            visited.update(strip)
            strip = (region & set(adjacent(strip))) - visited
        return [[int((x, y) in inside) for x in range(shape[1])] for y in range(shape[0])]

    return dict(shared_edges=sum(p in b for p in adjacent(a)), first=band(a, b), second=band(b, a),
                width=width, inset=inset)


def chroma_change(area1, chroma1, area2, chroma2, *, comparable, tracked):
    """D106. Exact midpoint decomposition on the same tracked region."""
    flag(comparable, tracked)
    for a, c in ((area1, chroma1), (area2, chroma2)):
        require(number(a) >= 0, "Negative projected area")
        if a or c is not None:
            require(number(c) >= 0, "Negative mean chroma")
    if not (area1 and area2 and comparable and tracked):
        return None
    return dict(area_effect=(area2-area1)*(chroma1+chroma2)/2,
                mean_effect=(chroma2-chroma1)*(area1+area2)/2,
                total=area2*chroma2-area1*chroma1)
