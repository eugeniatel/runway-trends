"""D136, D141, D143. Work in a single projection, region and state."""

from ..observations.storage import text
from .checks import fields, names, nonnegative, number, positive


def layer_coverage(zones, *, region_area, depth, kind):
    """Summarize disjoint, independently traced projected zones.

    Each zone gives id, area, stack (distinct stratum, passage or owner
    identifiers), and complete (whether depth is exact). Reuse a stratum
    identifier across separated visible portions. Name two passages of a
    fold separately, but its physical owner only once on an owner map.
    Omit uninspectable zones. An empty *complete* stack is observed zero.
    Visible segmentation alone cannot establish concealed depth or owners.
    """
    positive(region_area)
    if type(depth) is not int or depth < 1 or kind not in ("apparent", "passages", "owners"):
        raise ValueError("Declare a positive depth and one inventory")
    if not isinstance(zones, list):
        raise ValueError("Expected a list of disjoint zones")
    seen, units = set(), set()
    traced = exact = weighted = qualifying = supported = 0
    exact_max = lower_max = None
    for zone in zones:
        fields(zone, ("id", "area", "stack", "complete"))
        key, stack = zone["id"], zone["stack"]
        text(key)
        if key in seen or type(zone["complete"]) is not bool:
            raise ValueError("Expected distinct zones with explicit completeness")
        seen.add(key)
        if stack != [] or not zone["complete"]:
            names(stack)
        units.update(stack)
        area = positive(zone["area"])
        traced += area
        if traced > region_area:
            raise ValueError("Traced area exceeds the declared region")
        local = len(stack)
        lower_max = max(lower_max or 0, local)
        if local >= depth:
            supported += area
        if zone["complete"]:
            exact += area
            weighted += area * local
            exact_max = max(exact_max or 0, local)
            if local >= depth:
                qualifying += area
    return dict(kind=kind, depth=depth, region_area=region_area, traced_area=traced,
                distinct_supported=len(units), maximum_lower_bound=lower_max,
                assessable_area=exact, assessable_share=exact / region_area,
                maximum_on_assessable=exact_max,
                mean_on_assessable=number(weighted / exact) if exact else None,
                coverage_on_assessable=qualifying / exact if exact else None,
                supported_area_at_depth=supported, minimum_share=supported / region_area)


def exposure(visible_area, assessable_area, *, established_footprint=None):
    """Visible contribution to R vs visibility of B. Supply a complete footprint only."""
    nonnegative(visible_area)
    positive(assessable_area)
    if visible_area > assessable_area:
        raise ValueError("Visible area exceeds the assessable region")
    fraction = None
    if established_footprint is not None:
        if visible_area > positive(established_footprint):
            raise ValueError("Visible area exceeds the established footprint")
        fraction = visible_area / established_footprint
    return dict(visible_contribution=visible_area / assessable_area, visible_fraction=fraction)
