"""Descriptive checks against earlier, exposed machine readings (D42, D56, D166–174).

The primary pipeline does not read these files. Compare only after collecting
and freezing the independent image outputs. Never fit cutoffs to the results.
"""

from itertools import combinations
from pathlib import Path
from statistics import median

from ..gallery.inputs import normalize
from ..photo import pilot, roster
from ..photo.matching import _annotations
from ..visual.adapters import digest, parse
from . import evaluation

# Each mapping is a question to inspect. The labels are not interchangeable.
MAPPING = {
    "seg_pants": "trouser_form", "seg_bag": "bag",
    "seg_hat": "head_cover", "seg_eyewear": "eyewear",
    "geo_lower_spread": "lower_flare",
    "surface_hue_echo": "hue_echo", "surface_light_dark": "light_dark",
}
LIMITS = [
    "The closest comparisons are bag and trousers. Inspect long divided legs, "
    "carried bodies and occlusion. Mask support alone cannot settle either.",
    "Hat and sunglasses are narrower labels than head covering and eyewear.",
    "Projected lower width can reflect a stride. Color detectors can miss tiny separated trims.",
    "Waist narrowing does not prove garment shaping. Repeated edges do not establish a motif. "
    "Neither pair is scored. An upper/lower border cannot prove layers.",
]


def _rank(scores, score):
    if score is None:
        return None
    return [1 + sum(v > score for v in scores), sum(v >= score for v in scores)]


def _counts(entries):
    scored = [e for e in entries if e["score"] is not None]
    return dict(pairs=len(entries), scored=len(scored),
                median_score=median([e["score"] for e in scored]) if scored else None,
                adjacent=sum(e["positions"][1] == e["positions"][0] + 1 for e in entries),
                either_top5=sum(e["either_top5"] for e in scored),
                mutual_top5=sum(e["mutual_top5"] for e in scored))


def _summary(entries):
    labels = sorted({e["reading"] for e in entries})
    return {label: _counts([e for e in entries if e["reading"] == label]) for label in labels}


def retrieval(rows, pairs, annotations, scenarios):
    """Rank from both endpoints among scored neighbors in the same gallery only."""
    scores, table, entries = {}, {}, []
    for i, row in enumerate(rows):
        scores[i] = []
    for p in pairs:
        i, j, value = p["left"], p["right"], p["score"]
        name = rows[i]["gallery"]
        if name != rows[j]["gallery"]:
            continue
        table[name, rows[i]["number"], rows[j]["number"]] = (i, j, value)
        if value is not None:
            scores[i].append(value)
            scores[j].append(value)
    lookup = {}
    for name, cases in annotations.items():
        for (a, b), note in cases.items():
            i, j, value = table[name, a, b]
            ranks = [_rank(scores[k], value) for k in (i, j)]
            passed = [rank is not None and rank[1] <= 5 for rank in ranks]
            item = dict(gallery=name, positions=[a, b], reading=note["reading"],
                        scope=note["scope"], score=value, rank_ranges=ranks,
                        scored_neighbors=[len(scores[k]) for k in (i, j)],
                        either_top5=any(passed), mutual_top5=all(passed))
            entries.append(item)
            lookup[name, a, b] = item

    results = {}
    for scenario, by_gallery in scenarios.items():
        groups = []
        for name, sets in by_gallery.items():
            for group in sets:
                links = [lookup.get((name, a, b)) for a, b in combinations(sorted(group), 2)]
                complete = all(link and link["score"] is not None for link in links)
                groups.append(dict(gallery=name, positions=group, links=len(links),
                                   complete=complete,
                                   either_top5=complete and all(e["either_top5"] for e in links),
                                   mutual_top5=complete and all(e["mutual_top5"] for e in links)))
        results[scenario] = dict(groups=groups, count=len(groups),
                                 complete=sum(g["complete"] for g in groups),
                                 either_top5=sum(g["either_top5"] for g in groups),
                                 mutual_top5=sum(g["mutual_top5"] for g in groups))
    return dict(
        summary=_summary(entries),
        nonadjacent=_summary([e for e in entries if e["positions"][1] - e["positions"][0] > 1]),
        comparisons=entries, scenarios=results,
        interpretation=[
            "Uncalibrated retrieval on selected earlier readings at differing scopes. "
            "All unannotated pairs, including all cross-gallery pairs, are unjudged.",
            "Ranks are among scored neighbors within the same gallery. Only ties wholly "
            "inside five count. Either endpoint can retrieve a pair. Mutual requires both. "
            "Groups require all links. Scenarios overlap.",
            "Nearby photographs are overrepresented. Check the nonadjacent subset separately."])


def compare(path, rows, pairs):
    """Bind the operator's optional historical comparison after inference."""
    path = Path(path).absolute()
    if path.parts[-3:] != ("work", "phase16", "plan.json"):
        raise ValueError("Expected the prior work/phase16/plan.json")
    config = parse(path.read_text(encoding="utf-8"))
    ref, plan, context, provenance, _ = pilot.load(
        path.parents[2] / "work/phase13/integrated.json", config)
    if [roster.identity(g, r) for g, r in roster.positions(ref)] != [
            roster.identity(r["gallery"], r) for r in rows]:
        raise ValueError("Comparison requires the exact historical roster and order")
    _, sources = normalize(ref)
    annotations = _annotations(ref, context["matches"], sources)
    return dict(reference_sha256=digest(ref), config_sha256=digest(config),
                source_sha256=provenance["sha256"], scope=LIMITS,
                definitions={key: ref["definitions"][key] for key in MAPPING.values()},
                evaluation=evaluation.analyze(rows, ref, MAPPING),
                retrieval=retrieval(rows, pairs, annotations, plan["families"]))
