"""Each count block has one denominator. A zero denominator gives no estimate."""

from collections import Counter

from ..recognition import geometry
from ..visual.adapters import digest


def _block(n, **counts):
    return dict(denominator=n, counts=counts)


def _cells(rows, detectors):
    codes = Counter(r["tests"][d] for r in rows for d in detectors)
    n = sum(codes.values())
    resolved = codes["1"] + codes["0"]
    return _block(n, positive=codes["1"], negative=codes["0"], ambiguous=codes["?"],
                  insufficient=codes["x"], unexamined=codes["u"], resolved=resolved,
                  unresolved=n - resolved, withheld=sum(d in r["withheld"]
                                                        for r in rows for d in detectors))


def _similarity(pairs):
    return _block(len(pairs), usable=sum(p["score"] is not None for p in pairs),
                  usable_upper=sum(p["upper"] is not None for p in pairs),
                  usable_lower=sum(p["lower"] is not None for p in pairs))


def _automatic(rows, queue, pairs):
    keys = rows[0]["tests"]
    priorities = Counter(q["priority"] for q in queue)
    review = _block(len(queue), **{k: priorities[k] for k in (
        "foreground", "detached", "open", "sample_resolved")})
    review["counts"].update(with_open=sum(bool(q["open"]) for q in queue),
                            with_veto=sum(bool(q["withheld"]) for q in queue))
    return dict(cells=_cells(rows, keys), geometry=_cells(rows, geometry.DEFINITIONS),
                detectors={k: _cells(rows, [k]) for k in keys}, review=review,
                similarity=_similarity(pairs))


def _agreement(rows, detectors):
    """Keep disagreements conditional on exactly the jointly resolved cells."""
    joint = []
    counts = Counter()
    for i, row in enumerate(rows):
        for d in sorted(detectors):
            claim = row["claims"][d]
            model, prior = claim["model"], claim["prior"]
            counts[model, prior] += 1
            if prior in ("1", "0") and model in ("1", "0"):
                joint.append([i, d])
    positives = sum(v for (_, p), v in counts.items() if p == "1")
    missed = positives - counts["1", "1"]
    disputed = sum(v for (_, p), v in counts.items() if p == "disputed")
    opposites = counts["1", "0"] + counts["0", "1"]
    return dict(
        mapped=_block(sum(counts.values()), jointly_resolved=len(joint),
                      prior_positive=positives, prior_disputed=disputed),
        jointly_resolved=dict(_block(len(joint), opposites=opposites),
                              population_sha256=digest(joint)),
        prior_positive=_block(positives, without_model_positive=missed,
                              model_negative=counts["0", "1"],
                              model_unresolved=missed - counts["0", "1"]))


def _retrieval(entries, pool):
    # All selected links stay in the top-five denominator, including unscored links.
    result = {}
    for label in sorted({e["reading"] for e in entries}):
        group = [e for e in entries if e["reading"] == label]
        result[label] = dict(
            coverage=_block(len(group), scored=sum(e["score"] is not None for e in group)),
            ranking=dict(_block(len(group), either_top5=sum(e["either_top5"] for e in group),
                                mutual_top5=sum(e["mutual_top5"] for e in group)),
                         pool_sha256=pool))
    return result


def _exposed(previous, rows, pairs, gallery):
    def selected(r):
        return gallery is None or r["gallery"] == gallery

    # A change of scored neighbors can change a rank with no change of pair score.
    pool = digest([[p["left"], p["right"]] for p in pairs if p["score"] is not None
                   and rows[p["left"]]["gallery"] == rows[p["right"]]["gallery"]
                   and selected(rows[p["left"]])])
    entries = [e for e in previous["retrieval"]["comparisons"] if selected(e)]
    distant = [e for e in entries if e["positions"][1] - e["positions"][0] > 1]
    trace = [r for r in previous["evaluation"]["rows"] if selected(r)]
    keys = previous["evaluation"]["mapping"]
    return dict(agreement=_agreement(trace, keys),
                detectors={k: _agreement(trace, [k]) for k in keys},
                retrieval=_retrieval(entries, pool), nonadjacent=_retrieval(distant, pool))


def measure(draft):
    rows, queue = draft["rows"], draft["review"]["queue"]
    pairs, previous = draft["similarity"]["pairs"], draft["previous"]
    names = [g["id"] for g in draft["request"]["galleries"]]
    within = {name: [] for name in names}
    across = []
    for pair in pairs:
        left, right = (rows[pair[side]]["gallery"] for side in ("left", "right"))
        (within[left] if left == right else across).append(pair)
    groups = {}
    for name in names:
        groups[name] = _automatic([r for r in rows if r["gallery"] == name],
                                  [q for q in queue if q["gallery"] == name], within[name])
    automatic = dict(overall=_automatic(rows, queue, pairs), galleries=groups,
                     cross_gallery_similarity=_similarity(across))
    exposed = None
    if previous is not None:
        exposed = dict(overall=_exposed(previous, rows, pairs, None),
                       galleries={name: _exposed(previous, rows, pairs, name) for name in names})
    return automatic, exposed
