"""Private automatic photograph analysis. Historical evidence is optional and comes last."""

from collections import Counter
from copy import deepcopy
from itertools import combinations
from math import isfinite

from .. import gallery
from ..gallery.inputs import CODES, normalize, normalize_plan
from ..photo import roster
from ..photo.regions import REGIONS
from ..visual.adapters import digest
from . import checks, foreground, garments, geometry, provenance, similarity, surfaces


# Descriptive questions chosen for this instrument, distinct from the earlier
# visual questions. Discovery still examines every unordered pair.
DEFAULT_PAIRS = (
    ("seg_upper", "seg_pants"), ("seg_bag", "seg_upper"),
    ("seg_upper_lower", "surface_hue_echo"), ("seg_dress", "surface_light_dark"),
    ("geo_waist_narrow", "geo_lower_spread"), ("surface_repeat", "geo_lower_spread"),
    ("surface_repeat", "seg_upper_lower"), ("seg_belt", "geo_waist_narrow"),
)


def definitions():
    result = {}
    for module in (garments, geometry, surfaces):
        if result.keys() & module.DEFINITIONS.keys():
            raise ValueError("Overlapping model questions")
        result.update(module.DEFINITIONS)
    return result


def _validate(section, expected):
    for field in ("tests", "scores", "cues"):
        if not isinstance(section.get(field), dict) or section[field].keys() != expected.keys():
            raise ValueError("Incomplete model output in " + field)
    if any(code not in CODES for code in section["tests"].values()):
        raise ValueError("Unexpected reading")
    for number in section["scores"].values():
        if number is not None and (type(number) not in (int, float) or not isfinite(number)
                                   or not 0 <= number <= 1):
            raise ValueError("Invalid model score")
    for name, places in section["regions"].items():
        if (section["tests"].get(name) != "1" or not isinstance(places, list)
                or not places or set(places).difference(REGIONS)):
            raise ValueError("Invalid proposed locations")


def inspect(ref, frame):
    """Keep the unmodified model outputs alongside the final foreground decisions."""
    selected, trace = foreground.select(frame)
    raw = {}
    row = dict(ref, foreground=trace, tests={}, scores={}, cues={}, regions={})
    for name, module in (("garments", garments), ("geometry", geometry), ("surfaces", surfaces)):
        section = module.analyze(selected)
        _validate(section, module.DEFINITIONS)
        for field in ("tests", "scores", "cues", "regions"):
            row[field].update(section[field])
        raw[name] = section
    row["evidence"] = raw
    row["descriptor"] = similarity.describe(selected)
    row["withheld"] = foreground.withhold(trace, row["tests"])
    for key, reason in row["withheld"].items():
        row["tests"][key] = "?" if trace["usable"] else "x"
        row["cues"][key] = reason
        row["scores"][key] = None
        row["regions"].pop(key, None)
    row["lower"] = raw["garments"]["lower"]
    if set(row["withheld"]) & {"seg_dress", "seg_pants", "seg_skirt"}:
        row["lower"] = "uncertain"
    return row


def _pairs(rows):
    result = similarity.analyze([dict(roster.identity(row["gallery"], row),
                                      descriptor=row["descriptor"]) for row in rows])
    pairs = result["pairs"]
    if len(pairs) != len(rows) * (len(rows)-1) // 2:
        raise ValueError("Incomplete photograph comparisons")
    for pair, (i, j) in zip(pairs, combinations(range(len(rows)), 2)):
        if (pair["left"], pair["right"]) != (i, j):
            raise ValueError("Pair indexes do not match the roster")
        score = pair["score"]
        if score is not None and (type(score) not in (float, int) or not 0 <= score <= 1):
            raise ValueError("Invalid similarity score")
    return result


def _review(rows):
    """Retain all readings, with a first-look queue even for a new, unlabelled gallery."""
    queue = []
    for row in rows:
        codes, trace = row["tests"], row["foreground"]
        open_keys = [key for key in sorted(codes) if codes[key] not in ("0", "1")]
        detached = [p for p in trace["detached"] if p["label"] in (1, 3, 4, 5, 6, 7, 8, 9, 10, 16, 17)]
        if not trace["usable"]:
            priority = "foreground"
        elif detached:
            priority = "detached"
        elif open_keys:
            priority = "open"
        else:
            priority = "sample_resolved"
        queue.append(dict(roster.identity(row["gallery"], row), priority=priority,
                          open=open_keys, detached=detached, withheld=sorted(row["withheld"])))
    order = ("foreground", "detached", "open", "sample_resolved")
    queue.sort(key=lambda q: (order.index(q["priority"]), -len(q["open"])))
    return dict(queue=queue, counts=dict(Counter(q["priority"] for q in queue)),
                actions=dict(foreground="Check the whole photograph and separate subjects.",
                             detached="Check disconnected areas against visible attachment and subject.",
                             open="Inspect competing readings and missing evidence.",
                             sample_resolved="Sample both positives and negatives for unproposed details."))


def analyze(folders, model, plan=None, *, compare=None):
    """Run an explicit segmenter. Neither model selection nor measurement sees prior labels."""
    request, paths = roster.prepare(folders, definitions())
    if plan is None:
        plan = {"pairs": [list(p) for p in DEFAULT_PAIRS]}
    # Store the effective plan so the exported packet and plan reproduce
    # the complete gallery result, including its plan digest.
    plan = normalize_plan(plan, normalize(roster.to_packet(request))[0])
    producer = provenance.current()
    metadata = deepcopy(model.metadata)
    rows = []
    for name, ref in roster.positions(request):
        key = ref["sha256"]
        rows.append(inspect(roster.identity(name, ref), model.predict(paths[key], key)))
    if model.metadata != metadata:
        raise ValueError("Model changed during run")
    reader = "recognition-v1/" + digest(metadata)
    fields = ("gallery", "number", "sha256", "lower", "tests", "regions", "cues")
    answers = dict(reader=reader, request_sha256=request["request_sha256"],
                   rows=[{key: row[key] for key in fields} for row in rows])
    packet = roster.to_packet(request, answers)
    analysis = gallery.analyze(packet, plan)
    comparison = _pairs(rows)
    roster.checked_paths(request, folders)
    draft = dict(version="recognition-v1", status="private_unreviewed_development",
                 producer=producer, model=metadata, request=request, answers=answers, packet=packet,
                 rows=rows, similarity=comparison, review=_review(rows), analysis=analysis,
                 limits=[
                     "Foreground gallery positions. No verified appearance identity or line assignment.",
                     "Operational signals only. A zero cannot rule out the actual garment or detail.",
                     "Mask patches can split or merge items. Adjacency does not establish physical layers.",
                     "An outline is not evidence of cut, and the grid does not identify textile techniques.",
                     "Scores are uncalibrated. No automatic approval, independent validation or trend claim."])
    frozen = digest(draft)
    previous = None
    if compare is not None:
        previous = checks.compare(compare, rows, comparison["pairs"])
        if frozen != digest(draft):
            raise ValueError("Earlier observations changed the new analysis")
    if producer != provenance.current():
        raise ValueError("Software or methodology changed during recognition")
    return dict(draft, automatic_sha256=frozen, previous=previous)


def overview(draft):
    """Small summary. Recheck always uses the complete draft."""
    result = {key: draft[key] for key in ("status", "limits", "automatic_sha256")}
    result["model"] = draft["model"]
    result["review"] = draft["review"]["counts"]
    result["overview"] = draft["analysis"]["overview"]
    result["similarity"] = dict(pairs=len(draft["similarity"]["pairs"]),
                                uncertainty=draft["similarity"]["uncertainty"])
    if draft["previous"]:
        prior = draft["previous"]
        result["comparison"] = dict(scope=prior["scope"], pooled=prior["evaluation"]["pooled"],
                                    retrieval=prior["retrieval"]["summary"])
    return result
