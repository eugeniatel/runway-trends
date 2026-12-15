"""Projected design evidence and counts. All instance IDs are caller-reconciled."""

from collections import defaultdict
from math import atan2, degrees, dist, hypot, pi, sqrt

from ._common import array, flag, interval, names, number, obj, point, ratio, require, text
from .rules import assess


def instances(window, rows):
    """D130. One application, one coordinate system, half-open [x0,y0,x1,y1).

    Each row has an instance_id, observed integer pixels, a reliable anchor
    or None, and a complete flag for the observed union. Repeated fragments
    with a common ID are reconciled. Inferred positions use only a predicted
    anchor. They never supply the missing center of an observed fragment.
    """
    x0, y0, x1, y1 = array(window, 4)
    require(all(type(v) is int for v in window) and x0 < x1 and y0 < y1, "Invalid window")

    def inside(p):
        return x0 <= p[0] < x1 and y0 <= p[1] < y1

    groups, predictions = {}, {}
    for row in array(rows):
        obj(row, ["instance_id"], ["pixels", "anchor", "complete", "predicted"])
        key = row["instance_id"]
        text(key)
        if "predicted" in row:
            require(len(row) == 2, "Predictions are separate from observed fragments")
            p = point(row["predicted"])
            require(predictions.setdefault(key, p) == p, "Conflicting predictions")
            continue
        obj(row, ("instance_id", "pixels", "anchor", "complete"))
        flag(row["complete"])
        pixels = {point(p) for p in array(row["pixels"])}
        require(pixels and all(type(v) is int for p in pixels for v in p), "Supply observed pixel coordinates")
        anchor = None if row["anchor"] is None else point(row["anchor"])
        data = groups.setdefault(key, dict(pixels=set(), anchor=None, complete=row["complete"]))
        require(data["complete"] == row["complete"], "Conflicting completeness of the instance")
        if anchor is not None:
            require(data["anchor"] in (None, anchor), "Conflicting anchors")
            data["anchor"] = anchor
        data["pixels"].update(pixels)
    result = {k: [] for k in ("complete", "centered", "intersecting", "partial", "unresolved_center", "inferred")}
    union = set()
    for key, row in sorted(groups.items()):
        pixel_set, anchor = row["pixels"], row["anchor"]
        local = {p for p in pixel_set if inside(p)}
        if local:
            union.update(local)
            result["intersecting"].append(key)
            full = row["complete"] and local == pixel_set
            result["complete" if full else "partial"].append(key)
            if anchor is None:
                result["unresolved_center"].append(key)
        if anchor is not None and inside(anchor):
            result["centered"].append(key)
    result["inferred"] = [key for key in sorted(predictions.keys()-groups.keys()) if inside(predictions[key])]
    area = (x1-x0)*(y1-y0)
    n, u = len(result["centered"]), len(result["unresolved_center"])
    return dict(window=window, ids=result, counts={k: len(v) for k, v in result.items()},
                center_bounds=[n, n+u], center_density=[n/area, (n+u)/area],
                visible_mark_pixels=len(union), area=area, visible_mark_fraction=len(union)/area)


def geometry(pixels, *, owner_span, motif_span, comparable, complete):
    """D119. Width endpoints are half-open and measured at a common y.

    Preserve visible area and partial geometry. Whole-instance scale needs
    both completeness and comparable local owner endpoints.
    """
    flag(comparable, complete)
    pts = {point(p) for p in array(pixels)}
    require(pts and all(type(x) is int for p in pts for x in p), "Need segmented pixels")
    x, y = zip(*pts)
    left, right, level = [number(x) for x in array(owner_span, 3)]
    a, b, height = [number(x) for x in array(motif_span, 3)]
    require(right > left and b > a, "Nonpositive width")
    valid = comparable and complete and height == level and left <= a < b <= right
    return dict(visible_pixels=len(pts), equivalent_diameter=2*sqrt(len(pts)/pi),
                bounds=[min(x), min(y), max(x)+1, max(y)+1],
                owner_span=owner_span, motif_span=motif_span,
                relative_width=(b-a)/(right-left) if valid else None)


def repeat(origin, neighbor, *, second=None, withheld, comparable):
    """D118 and D126. Evaluate candidate projected displacements, without fitting cutoffs.

    withheld rows contain integer lattice indices and a separately identified
    observed point. The first basis neighbors cannot verify their own fit.
    Report residuals and which checks exist. Interpretation is manual.
    """
    flag(comparable)
    x, y = point(origin)
    a, b = point(neighbor)
    u = [a-x, b-y]
    require(hypot(*u), "Zero displacement")
    v = [0., 0.]
    if second is not None:
        c, d = point(second)
        v = [c-x, d-y]
        require(u[0]*v[1] != u[1]*v[0], "Second translation must be non-collinear")
    used = {(0, 0), (1, 0), (0, 1)}
    checks, points = [], {(x, y), (a, b)}
    if second is not None:
        points.add((c, d))
    for row in array(withheld):
        obj(row, ["index", "point"])
        i, j = array(row["index"], 2)
        p = point(row["point"])
        require(type(i) is int and type(j) is int and (second is not None or not j)
                and (i, j) not in used and p not in points, "Need distinct, withheld correspondences")
        used.add((i, j))
        points.add(p)
        expected = [x+i*u[0]+j*v[0], y+i*u[1]+j*v[1]]
        error = dist(expected, p)
        checks.append(dict(index=[i, j], predicted=expected, observed=list(p),
                           residual=error if comparable else None,
                           relative_to_first=error/hypot(*u) if comparable else None))
    return dict(origin=origin, first=u, second=v if second is not None else None,
                first_pitch=hypot(*u), second_pitch=hypot(*v) if second is not None else None,
                combined_check=any(all(c["index"]) for c in checks), checks=checks,
                comparable=comparable)


def landmark_residuals(before, after, *, anchors, reflect, comparable):
    """D125/D132. Fit a projected similarity on two named point pairs only.

    Evaluate every other mutually visible pair, retaining misses in either
    direction. Reflection conjugates image coordinates before rotation.
    Positive angles are clockwise in an image with y increasing downwards.
    Residuals alone cannot establish an artwork or production identity.
    """
    flag(reflect, comparable)
    require(isinstance(before, dict) and isinstance(after, dict), "Use named landmark maps")
    text(*before, *after)
    first, second = array(anchors, 2)
    common = before.keys() & after.keys()
    require(names(anchors) <= common, "Fit requires two distinct common landmarks")
    left = {k: complex(*point(p)) for k, p in before.items()}
    right = {k: complex(*point(p)) for k, p in after.items()}
    if reflect:
        left = {k: z.conjugate() for k, z in left.items()}
    u, v = left[second]-left[first], right[second]-right[first]
    require(u and v, "Coincident fit points")
    result = dict(before=before, after=after, anchors=anchors, reflect=reflect, comparable=comparable,
                  unmatched_before=sorted(before.keys()-common), unmatched_after=sorted(after.keys()-common),
                  transform=None, withheld={})
    if not comparable:
        return result
    factor = v / u
    offset = right[first] - factor*left[first]
    result["transform"] = dict(scale=abs(factor), rotation_degrees=degrees(atan2(factor.imag, factor.real)),
                               translation=[offset.real, offset.imag])
    for k in sorted(common-set(anchors)):
        predicted = left[k]*factor + offset
        error = abs(predicted-right[k])
        result["withheld"][k] = dict(predicted=[predicted.real, predicted.imag],
                                    residual=error, relative_to_anchor_span=error/abs(v))
    return result


def compare_design(cues, *, before, after, comparable_colors, layout, execution):
    """D125. Compare assessed color labels on homologous elements only.

    before and after map distinct element IDs to supported color terms.
    No new artwork ID, physical equivalence or transitive match is inferred.
    """
    flag(comparable_colors)
    require(layout in ("same", "different", "unresolved") and
            execution in ("same", "different", "unresolved"), "Invalid comparison")
    for mapping in (before, after):
        require(isinstance(mapping, dict), "Supply color mappings")
        text(*mapping, *mapping.values())
    artwork = assess("surfaces_artwork", cues)
    changed = [k for k in sorted(before.keys() & after.keys()) if before[k] != after[k]]
    colorway = "unresolved"
    if comparable_colors and artwork["status"] == "present" and before and before.keys() == after.keys():
        colorway = "recolored" if changed else "same_observed_mapping"
    return dict(artwork=artwork, colorway=colorway, changed_elements=changed,
                layout=layout, execution=execution)


def design_bounds(ids, *, same, different):
    """D130. Exact feasible bounds for small sets with hard identity constraints.

    Supply confirmed equivalences only. Visual similarity is not a must-link.
    Contract identities, then find a minimum coloring of the incompatibility
    graph by branch and bound. Unmerged blocks give the feasible maximum.
    """
    nodes = names(ids)
    owner = {x: x for x in nodes}

    def pairs(rows):
        for pair in array(rows):
            i, j = array(pair, 2)
            text(i, j)
            require(i in nodes and j in nodes and i != j, "Need distinct scoped design IDs")
            yield i, j

    for i, j in pairs(same):
        a, b = owner[i], owner[j]
        if a != b:
            for x in owner:
                if owner[x] == b:
                    owner[x] = a
    members = defaultdict(set)
    for x, root in owner.items():
        members[root].add(x)
    edges = {x: set() for x in members}
    for i, j in pairs(different):
        a, b = owner[i], owner[j]
        require(a != b, "Contradictory design constraints")
        edges[a].add(b)
        edges[b].add(a)
    order = sorted(members, key=lambda x: (-len(edges[x]), x))
    best = [{k} for k in order]

    def visit(index, groups):
        nonlocal best
        if len(groups) >= len(best):
            return
        if index == len(order):
            best = [g.copy() for g in groups]
            return
        node = order[index]
        for g in groups:
            if not (g & edges[node]):
                g.add(node)
                visit(index + 1, groups)
                g.remove(node)
        visit(index + 1, groups + [{node}])

    visit(0, [])
    return dict(minimum=len(best), maximum=len(order),
                minimum_example=[sorted(set().union(*(members[x] for x in group))) for group in best],
                maximum_example=[sorted(members[x]) for x in order])
