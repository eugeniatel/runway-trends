"""D153–D162. Descriptive rhythm and exploratory structure of one collection.

    data = sequence.with_orders(db, dataset)  # a current collection.build result
    report = sequence.analyze(data, {
        "questions": ["grid", "crossings"], "lags": [1, 2],
        "windows": [1, 2], "intervals": [[1, 3]],
        "scenarios": [
            {"name": "walk", "kind": "reconciled"},
            {"name": "gallery", "kind": "published", "source_id": "studio"},
            {"name": "possible", "kind": "hypothetical", "basis": "Test an unresolved center",
             "positions": ["a", "b", "c"], "assignments": {"grid": {"b": "present"}}}
        ]})
    current = sequence.recheck(db, report["results"][0])

Questions are distinct Phase 5 appearance measures. For numeric progression
supply a separate "progressions" mapping e.g. {"hem": {"dimension": "below",
"unit": "px", "comparability": "Matched endpoints and scale", "precision":
"Recorded to one pixel"}}. This compares original values of one eligible
direct member per appearance, never the prevalence of numeric descriptions.
Use questions=[] for numeric-only work. All report selections come from data.

Request named scenarios explicitly. Reconciled order uses all current
reconciled reviews. Planned, published, observed and edited orders require
their own source_id and use registered ranks in that source's precedence
graph. No slot numbers supply edges. Incomplete graphs retain their rank
ranges and withhold position statistics. Only hypothetical scenarios take
positions. List each registered ID once. A nested list represents a tie,
null one missing appearance and {"gap":"unknown"} an unmeasured interval.
Ties and unknown distances divide spans. Assignments are optional, by alias
and ID, "present" or "absent" for unresolved eligible cells. They affect
the entire scenario but never become supporting observations. Alternatives
are caller-supplied sensitivity checks, not an exhaustive feasibility proof.

Positions, lag endpoints and inclusive intervals are one-based within each
intact span. entry_start indexes the first entry in the supplied positions.
Intervals require a single intact span. Lags default to [1], exploratory
symmetric window widths to [1,2]. All eligible members have equal weight.
For transitions, supported_count counts identified pairs. count and share
require a nonempty fully resolved joint comparison. conditional uses eligible
starts with A, conditional_among_resolved only known starts with resolved B.
Section scans use binary columns separately. Width null compares the whole
left and right flanks. No automatic combination with continuous dimensions,
source chapter labels or staging cues. Numeric movements and individual
changes across binary dimensions are retained separately for review.
Order IDs and the snapshot digest must travel with results. recheck_orders
accepts an enriched dataset, its orders value or a result. recheck additionally
replays measurements and analysis. Neither API writes a result or review.
"""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations, product
from pathlib import Path

from .orders import (context_of, digest, label, recheck_orders, scenario, spans,
                     with_orders)
from .readings import (ABSENT, MISSING, PRESENT, UNKNOWN, assignments, project)
from .rhythm import progression, rhythm, transition
from .structure import compare_dimensions, overlap, sections, stability

__all__ = ["analyze", "with_orders", "recheck_orders", "recheck"]
METHOD = "sequence-edition5-v1/sha256:" + digest({
    path.name: sha256(path.read_bytes()).hexdigest()
    for path in Path(__file__).resolve().parent.glob("*.py")})


def _positive(items):
    if not isinstance(items, list) or not items or any(type(i) is not int or i < 1 for i in items):
        raise ValueError("Use a nonempty list of positive integers")
    return items


def _parameters(request):
    allowed = {"questions", "progressions", "scenarios", "windows", "lags", "intervals"}
    if not isinstance(request, dict) or set(request) - allowed:
        raise ValueError("Unexpected sequence request")
    questions, numeric = request.get("questions"), request.get("progressions", {})
    if not isinstance(questions, list) or not isinstance(numeric, dict):
        raise ValueError("List binary questions and map numeric progressions separately")
    keys = [label(k) for k in questions + sorted(numeric)]
    if not keys or len(keys) != len(set(keys)) or any(not isinstance(v, dict) for v in numeric.values()):
        raise ValueError("Provide distinct questions and explicit numeric settings")
    scenarios = request.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise ValueError("Name each order scenario to examine")
    intervals = request.get("intervals", [])
    if not isinstance(intervals, list):
        raise ValueError("Use a list of intervals")
    for pair in intervals:
        if len(_positive(pair)) != 2 or pair[1] < pair[0]:
            raise ValueError("Use inclusive intervals [first,last]")
    lags = _positive(request.get("lags", [1]))
    windows = _positive(request.get("windows", [1, 2]))
    if len(set(lags)) != len(lags) or len(set(windows)) != len(windows):
        raise ValueError("Repeated lags or windows")
    return keys, numeric, dict(intervals=intervals, lags=lags, windows=windows)


def _span(start, positions, states, numeric, measures, settings, intervals):
    table = {key: [column.get(a, MISSING) for a in positions] for key, column in states.items()}
    features = {key: dict(rhythm(positions, column, intervals), sections=sections(column, settings["windows"]))
                for key, column in table.items()}
    transitions = [transition(a, b, table[a], table[b], lag)
                   for a, b, lag in product(table, table, settings["lags"])]
    overlaps = [overlap(a, b, positions, table, measures) for a, b in combinations(table, 2)]
    progressions = {key: progression([measures[key]["cases"][a]["amount"] if a else None
                                      for a in positions]) for key in numeric}
    return dict(entry_start=start, positions=positions, states=table, features=features,
                dimensions=compare_dimensions(features, table),
                transitions=transitions, overlaps=overlaps, progressions=progressions)


def _evaluate(spec, context, binary, numeric, measures, settings):
    result = scenario(spec, context)
    columns = assignments(spec, binary, measures)
    result.update(assignments=spec.get("assignments", {}), spans=[])
    positions = result["positions"]
    if positions is None:
        return result
    blocks = list(spans(positions))
    intervals = settings["intervals"]
    if intervals and (len(blocks) != 1 or blocks[0][1] != positions
                      or any(end > len(positions) for first, end in intervals)):
        result["intervals_withheld"] = "Requested intervals require one intact span of sufficient extent"
        intervals = []
    result["spans"] = [_span(start, ids, columns, numeric, measures, settings, intervals)
                       for start, ids in blocks]
    return result


def _pointers(measures, scenarios, looks):
    # A case may support one alias and contradict another. Never cite an
    # assigned center or a speculative order as a positive observation.
    support, negative, unresolved = set(), set(), set()
    for measure in measures.values():
        for look, case in measure["cases"].items():
            if case["status"] in (PRESENT, "measured"):
                support.add(look)
            elif case["status"] == ABSENT:
                negative.add(look)
            elif case["status"] in (*UNKNOWN, "withheld", "unresolved"):
                unresolved.add(look)
    for record in scenarios:
        if record["positions"] is None:
            unresolved.update(looks)
        else:
            for entry in record["positions"]:
                if isinstance(entry, list):
                    unresolved.update(entry)
    return dict(support=sorted(support), counterexamples=sorted(negative), unresolved=sorted(unresolved))


def analyze(dataset, request):
    """Return one replayable cross-scenario result, including withheld comparisons."""
    digest(request)
    keys, progressions, settings = _parameters(request)
    context = context_of(dataset)
    if set(keys) - dataset["questions"].keys():
        raise ValueError("Unknown question alias")
    measures = {k: project(dataset, k, progressions.get(k)) for k in keys}
    if len({m["pin"]["revision"] for m in measures.values()}) != len(keys):
        raise ValueError("Use one alias per measurement")
    binary = [k for k in request["questions"] if not measures[k]["withheld_reason"]]
    numeric = [k for k in sorted(progressions) if not measures[k]["withheld_reason"]]
    scenarios = [_evaluate(spec, context, binary, numeric, measures, settings)
                 for spec in request["scenarios"]]
    if len({s["name"] for s in scenarios}) != len(scenarios):
        raise ValueError("Name scenarios uniquely")
    pins = [m["pin"] for m in measures.values()]
    for record in scenarios:
        # A hypothetical ordering checks all supported reconciled constraints.
        active = record["pins"] if record["kind"] != "hypothetical" else next(
            track["pins"] for track in context["tracks"] if track["kind"] == "reconciled")
        pins.extend(pin for pin in active if pin not in pins)
    limits = [
        "One registered collection only. Source ranks and hypothetical completions cannot establish runway adjacency.",
        "Runs are observed within spans. Ties and unmeasured gaps interrupt spans. Missing positions retain their lag.",
        "Share limits cover unresolved eligible members only. Missing positions and exclusions stay outside "
        "those denominators. Gap limits allow missing positions to contain either state.",
        "The search compares an undivided passage with every single split by resolved share, retaining all "
        "largest nonzero absolute changes. Window widths are exploratory. No chapter or intent is inferred.",
        "Stability compares only the listed scenarios. Hypothetical assignments and orders are assumptions. "
        "No independent validation, calibration or inference."
    ]
    if numeric:
        limits.append("Numeric directions compare recorded values only. Comparability and precision are supplied assumptions.")
    if len(binary) > 1:
        limits.append("Overlap counts co-membership per jointly eligible look. Bridge candidates additionally need "
                      "joint view or state evidence and contrasting immediate flanks.")
    for key, m in measures.items():
        if m["withheld_reason"]:
            limits.append(f"{key} withheld. {m['withheld_reason']}")
    for s in scenarios:
        for field in ("withheld_reason", "intervals_withheld"):
            if s.get(field):
                limits.append(f"{s['name']}. {s[field]}")
        if s.get("conflicts"):
            limits.append(f"{s['name']} contradicts supported precedence and is counterfactual.")
    summary = dict(unit="Registered appearance positions and directed position pairs within each span",
                   case_pointers="Observed positive or measured, negative, and unresolved across aliases or order",
                   measures=measures, settings=settings, stability=stability(scenarios, binary),
                   scenarios=scenarios)
    result = dict(event_id=context["event_id"], module="sequence", kind="presentation_sequence",
                  method=METHOD, request=request, question_ids=keys, pins=pins, order_context=context,
                  limitations=limits, summary=summary, **_pointers(measures, scenarios, context["appearances"]))
    result["id"] = "sequence-" + digest(result)
    return deepcopy(dict(event_id=context["event_id"], results=[result], limitations=limits))


def recheck(db, result):
    """Replay against current measurement heads AND all current order evidence."""
    from .. import measurement
    from ..evidence._base import atomic

    with atomic(db):
        try:
            if not recheck_orders(db, result):
                return False
            event = result["event_id"]
            questions = {}
            for key in result["question_ids"]:
                m = result["summary"]["measures"][key]
                detail = measurement.detail(db, event, m["pin"]["revision"])
                if not detail["current"]:
                    return False
                questions[key] = dict(detail, scenario=m["scenario"])
            raw = dict(event_id=event, appearances=result["order_context"]["appearances"], questions=questions)
            replay = analyze(with_orders(db, raw), result["request"])["results"][0]
            return digest(result) == digest(replay)
        except (KeyError, TypeError, ValueError):
            return False
