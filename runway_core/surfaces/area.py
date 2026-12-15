"""Projected areas on one fixed raster per call. No physical area inference.

Rows run downwards, columns rightwards. Supply rectangular binary arrays
(0/1 or booleans). Masks outside the eligible domain are clipped. Unseen
areas outside the projection need separate observations. Recompute complete
alternative masks if membership of the denominator itself is uncertain.
"""

import math
from ._common import array, flag, interval, names, obj, ratio, require, text


def _mask(mask, shape):
    h, w = shape
    selected = set()
    for y, row in enumerate(array(mask, h)):
        for x, bit in enumerate(array(row, w)):
            require(type(bit) in (int, bool) and bit in (0, 1), "Expected binary mask")
            if bit:
                selected.add((x, y))
    return selected


def _domain(mask):
    require(array(mask) and array(mask[0]), "Empty raster")
    shape = (len(mask), len(mask[0]))
    return _mask(mask, shape), shape


def _union(masks, shape, domain):
    result = set()
    for mask in array(masks):
        result.update(_mask(mask, shape) & domain)
    return result


def _measure(yes, possible, domain):
    return interval(len(yes & domain), len((possible - yes) & domain), len(domain))


def coverage(domain, confirmed, *, possible):
    """D94. Lists of masks. An explicit empty possible list asserts complete inspection."""
    v, shape = _domain(domain)
    return _measure(_union(confirmed, shape, v), _union(possible, shape, v), v)


def material_coverage(domain, *, footprint, occupied, openings, nearest, underlying,
                      nearest_unknown, underlying_unknown):
    """D84/D88/D94. All masks are local to a traced footprint in this view.

    Foremost and underlying contributions may overlap through transmission.
    Every unclassified footprint pixel remains unresolved for strands vs holes.
    """
    v, shape = _domain(domain)
    f = _mask(footprint, shape) & v
    solid, holes, front, back, fu, bu = [
        _mask(mask, shape) & v for mask in
        (occupied, openings, nearest, underlying, nearest_unknown, underlying_unknown)]
    require((solid | holes | front | back | fu | bu) <= f, "Contribution beyond footprint")
    require(not (solid & holes or front & fu or back & bu or fu & holes) and front <= solid,
            "Incompatible opening, occupancy or contributor masks")
    u = f - solid - holes
    return dict(footprint=_measure(f, set(), v), occupied=_measure(solid, u, v),
                strand_fraction=_measure(solid, u, f), open_fraction=_measure(holes, u, f),
                nearest=_measure(front, fu, v), underlying=_measure(back, bu, v),
                overlapping_contributions=len(front & back), unresolved_occupancy=len(u))


def pattern_coverage(domain, *, fields, marks, ground, unresolved, regions=None, possible_fields=None):
    """D120–121. Marks may also be isolated outside fields.

    Supply the ground mask at the same figure/ground level. Unassigned field
    pixels are unresolved even when a caller omitted them from the uncertainty mask.
    Within-field measures condition on confirmed field area only. Re-run
    complete mask alternatives to change that denominator.
    """
    v, shape = _domain(domain)
    f = _union(fields, shape, v)
    possible = _union([] if possible_fields is None else possible_fields, shape, v) - f
    m = _union(marks, shape, v)
    g = _mask(ground, shape) & v
    u = (_mask(unresolved, shape) & v) | (f - m - g)
    require(g <= f and not (m & g or u & (m | g)), "Incompatible ground, marks or uncertainty")
    result = dict(field=_measure(f, possible, v), marks=_measure(m, u, v),
                  occupancy=_measure(m, u, f), ground=_measure(g, u, f),
                  unresolved_share=ratio(len(u), len(v)), regions={})
    if regions is not None:
        require(isinstance(regions, dict), "Expected named region masks")
        text(*regions)
        for name, mask in regions.items():
            r = _mask(mask, shape) & v
            result["regions"][name] = dict(field=_measure(f, possible, r), marks=_measure(m, u, r),
                                            share_of_confirmed_marks=ratio(len(m & r), len(m)))
    return result


def coverage_scenarios(scenarios):
    """D64, D94, D110, D130. Re-evaluate whole masks for each alternative.

    Never combine a numerator from one scenario with another denominator.
    A zero denominator leaves the envelope conditional on defined cases.
    """
    require(isinstance(scenarios, dict) and scenarios, "Supply named alternatives")
    text(*scenarios)
    results = {}
    for key, entry in scenarios.items():
        obj(entry, ["domain", "confirmed", "possible"])
        results[key] = coverage(**entry)
    valid = [c for c in results.values() if c["total"]]
    return dict(scenarios=results, undefined=[k for k, v in results.items() if not v["total"]],
                lower=min((v["lower"] for v in valid), default=None),
                upper=max((v["upper"] for v in valid), default=None))


def aggregate_coverage(eligible, observations, *, event_id, protocol):
    """D94, D110. One standardized projection per appearance.

    Rows require the exact scope, source view, configuration, protocol,
    comparability judgment and a coverage() result. Missing looks receive
    [0,1] bounds in the all-eligible sensitivity calculation. A missing
    domain has unknown size, so pooling is only defined on usable looks.
    """
    text(event_id, protocol)
    population = names(eligible)
    seen, usable, skipped = set(), [], {}
    for row in array(observations):
        obj(row, ("event_id", "appearance_id", "view_id", "state_id", "protocol", "comparable", "coverage"))
        key = row["appearance_id"]
        text(key, row["view_id"], row["state_id"], row["protocol"])
        flag(row["comparable"])
        require(key in population and key not in seen and row["event_id"] == event_id,
                "Need one entry per eligible appearance within event")
        seen.add(key)
        c = row["coverage"]
        obj(c, ("confirmed", "unresolved", "total", "lower", "upper"))
        require(c == interval(c["confirmed"], c["unresolved"], c["total"]), "Inconsistent coverage")
        if not row["comparable"] or row["protocol"] != protocol:
            skipped[key] = "incomparable"
        elif not c["total"]:
            skipped[key] = "no visible domain"
        else:
            usable.append(c)
    for key in sorted(population - seen):
        skipped[key] = "missing"
    n = len(usable)
    lo = math.fsum(c["lower"] for c in usable)
    hi = math.fsum(c["upper"] for c in usable)
    pooled = interval(*(sum(c[k] for c in usable) for k in ("confirmed", "unresolved", "total")))
    return dict(event_id=event_id, protocol=protocol, eligible=len(population), usable=n, skipped=skipped,
                equal_look=[ratio(lo, n), ratio(hi, n)], pooled=pooled,
                eligible_sensitivity=[ratio(lo, len(population)), ratio(hi + len(skipped), len(population))])


def mask_audit(domain, reference, candidate):
    """D96/D114/D132. Compare supplied binary masks, separately per trait and scale."""
    v, shape = _domain(domain)
    a, b = (_mask(m, shape) & v for m in (reference, candidate))

    def boundary(s):
        return {p for p in s if any((p[0]+dx, p[1]+dy) not in s
                                    for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))}

    ea, eb = boundary(a), boundary(b)
    return dict(total=len(v), reference=len(a), candidate=len(b),
                missed=len(a-b), extra=len(b-a), iou=ratio(len(a & b), len(a | b)),
                boundary_iou=ratio(len(ea & eb), len(ea | eb)),
                recall=ratio(len(a & b), len(a)), precision=ratio(len(a & b), len(b)),
                signed_error_pp=ratio(100 * (len(b)-len(a)), len(v)),
                absolute_error_pp=ratio(100 * abs(len(b)-len(a)), len(v)))
