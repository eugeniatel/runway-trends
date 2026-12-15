"""D99, D103–104, D110–113. Palette calculations on supplied projections."""

from collections import Counter
from math import dist, fsum

from ._common import diversity, flag, interval, names, obj, ratio, require, text
from .area import _domain, _mask
from .color import oklab


def nested_palettes(clothing, fashion, styled, *, colors, unresolved, narrow, extended):
    """Exclusive projected palettes at a declared naming depth, in one view.

    Input scope masks already reflect visible ownership, including openings
    and foreground overlaps. A transparent composite gets one apparent color.
    Conflicting assignments, missing pixels and explicit unknowns remain
    unallocated. Re-run with alternative scope masks for uncertain ownership.
    """
    c, shape = _domain(clothing)
    f, s, u = [_mask(mask, shape) for mask in (fashion, styled, unresolved)]
    require(c <= f <= s, "Require nested visible scope masks")
    small, wide = names(narrow), names(extended)
    require(small <= wide, "Extended neutral convention must include narrow members")
    require(isinstance(colors, dict), "Supply named color masks")
    text(*colors)
    masks = {k: _mask(m, shape) & s for k, m in colors.items()}
    assignments = Counter(p for points in masks.values() for p in points)
    overlap = {p for p, n in assignments.items() if n > 1}
    unknown = (s - assignments.keys()) | overlap | (u & s)

    def palette(domain):
        n, missing = len(domain), len(domain & unknown)
        counts = {name: len((domain & pixels) - unknown) for name, pixels in masks.items()}

        def neutral(group):
            return interval(sum(counts.get(k, 0) for k in group), missing, n)

        ordered = sorted(counts, key=lambda name: (-counts[name], name))
        first = counts[ordered[0]] if ordered else 0
        second = counts[ordered[1]] if len(ordered) > 1 else 0
        if not n:
            rank, leaders = "no_domain", []
        elif missing and first <= second + missing:
            rank, leaders = "unresolved", []
        else:
            leaders = [k for k in ordered if counts[k] == first]
            rank = "tie" if len(leaders) > 1 else "largest"
        return dict(total=n, unresolved=missing, conflicts=len(overlap & domain), rank=rank,
                    leaders=leaders, coverage={k: interval(v, missing, n) for k, v in counts.items()},
                    resolved_diversity=diversity(counts), resolved_share=ratio(n-missing, n),
                    narrow=neutral(small), extended=neutral(wide))

    result = dict(clothing=palette(c), fashion=palette(f), styled=palette(s),
                  conventions=dict(narrow=sorted(small), extended=sorted(wide)))
    accessories = f-c
    result["accessory_pixels"] = len(accessories)
    result["accessory_roles"] = {
        k: ("repeated" if (c & pts) - unknown else "unresolved" if not c or c & unknown else "introduced")
        for k, pts in masks.items() if (accessories & pts) - unknown}
    return result


def clusters(sample, *, k, mode="medoid", iterations=50):
    """Deterministic, exploratory area-weighted medoids or Cartesian k-means.

    Farthest-first initialization from the modal RGB. Empty clusters drop
    out. Keep the histogram, assignments and residuals. Vary k externally.
    """
    require(type(k) is int and k > 0 and type(iterations) is int and iterations > 0
            and mode in ("medoid", "mean"), "Invalid candidate clustering")
    require(isinstance(sample, dict) and sample.get("conversion"), "Need a converted regional sample")
    hist = sample["summaries"]["observed"]
    if hist is None:
        return None
    weights = {tuple(entry["rgb"]): entry["count"] for entry in hist["histogram"]}
    colors = {rgb: oklab(list(rgb)) for rgb in sorted(weights)}
    centers = [colors[max(colors, key=weights.get)]]
    while len(centers) < min(k, len(colors)):
        centers.append(max(colors.values(), key=lambda lab: min(dist(lab, c) for c in centers)))
    seeds = centers[:]
    for step in range(1, iterations+1):
        groups = [[] for _ in centers]
        for rgb, lab in colors.items():
            groups[min(range(len(centers)), key=lambda i: dist(lab, centers[i]))].append(rgb)
        output = []
        for group in groups:
            if not group:
                continue
            mass = sum(weights[p] for p in group)
            representative = None
            if mode == "mean":
                center = [fsum(weights[p]*colors[p][i] for p in group)/mass for i in range(3)]
            else:
                representative = list(min(group, key=lambda p: fsum(
                    weights[q]*dist(colors[p], colors[q]) for q in group)))
                center = colors[tuple(representative)]
            residual = fsum(weights[p]*dist(colors[p], center) for p in group)/mass
            output.append(dict(center=center, representative=representative, pixels=mass,
                               members=[list(p) for p in group], mean_distance=residual))
        updated = [g["center"] for g in output]
        if centers == updated:
            break
        centers = updated
    return dict(method=mode, requested=k, seeds=seeds, clusters=output, iterations=step,
                source=sample["source"], region_id=sample["region_id"])


def _transport(left, right, a, b):
    """Balanced minimum-cost flow with integer capacities and OKLab costs.

    Successive shortest paths in the residual network allow reassignment
    of earlier matches. This is for small palettes, not a pixel graph.
    """
    n, m = len(left), len(right)
    source, sink = n+m, n+m+1
    graph = [[] for _ in range(sink+1)]

    def connect(u, v, cap, cost):
        graph[u].append([v, cap, cost, len(graph[v])])
        graph[v].append([u, 0, -cost, len(graph[u])-1])

    total = sum(left)*sum(right)
    for i, p in enumerate(left):
        connect(source, i, p*sum(right), 0.)
        for j in range(m):
            connect(i, n+j, total, dist(a[i], b[j]))
    for j, q in enumerate(right):
        connect(n+j, sink, q*sum(left), 0.)
    remaining = total
    while remaining:
        costs = [float("inf")] * len(graph)
        costs[source] = 0.
        prev = {}
        for _ in range(len(graph)-1):
            changed = False
            for u, edges in enumerate(graph):
                for index, (v, cap, cost, _) in enumerate(edges):
                    if cap and costs[u]+cost < costs[v]-1e-15:
                        costs[v] = costs[u]+cost
                        prev[v] = u, index
                        changed = True
            if not changed:
                break
        path, v = [], sink
        while v != source:
            require(v in prev and len(path) < len(graph), "Infeasible transport")
            u, index = prev[v]
            path.append(graph[u][index])
            v = u
        amount = min(edge[1] for edge in path)
        for edge in path:
            edge[1] -= amount
            graph[edge[0]][edge[3]][1] += amount
        remaining -= amount
    return fsum((total-cap)*cost for i in range(n) for v, cap, cost, _ in graph[i]
                if n <= v < n+m) / total


def compare_palettes(first, second, *, comparable):
    """Compare two resolved palettes at the same depth and spatial vocabulary.

    Each entry names its pixel mass, representative RGB and locations.
    Only use comparable, profile-managed samples for the numerical distance.
    """
    flag(comparable)

    def unpack(palette):
        require(isinstance(palette, dict) and palette, "Supply a nonempty resolved palette")
        text(*palette)
        weights, coords, places = [], [], set()
        for name, row in sorted(palette.items()):
            obj(row, ("pixels", "rgb", "locations"))
            require(type(row["pixels"]) is int and row["pixels"] > 0, "Need positive pixel counts")
            weights.append(row["pixels"])
            coords.append(oklab(row["rgb"]))
            for location in names(row["locations"]):
                places.add((name, location))
        mass = sum(weights)
        shares = {k: v["pixels"]/mass for k, v in palette.items()}
        spread = fsum(w*v*dist(x, y) for w, x in zip(weights, coords)
                     for v, y in zip(weights, coords))/(mass*mass)
        return weights, coords, places, shares, spread

    w1, a, loc1, p, q1 = unpack(first)
    w2, b, loc2, q, q2 = unpack(second)
    keys = p.keys() | q.keys()
    return dict(membership=len(p.keys() & q.keys())/len(keys),
                area_distance=fsum(abs(p.get(k, 0)-q.get(k, 0)) for k in keys)/2,
                transport_ok=_transport(w1, w2, a, b) if comparable else None,
                spatial=ratio(len(loc1 & loc2), len(loc1 | loc2)) if loc1 and loc2 else None,
                pairwise_ok=[q1, q2] if comparable else None)
