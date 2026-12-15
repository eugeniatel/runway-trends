"""Read-only historical analysis of the recorded prevalence of a trait.

    python3 -B -m runway_core.trends --db WORK analyze PLAN.json
    python3 -B -m runway_core.trends --db WORK recheck DRAFT.json
    python3 -B -m runway_core.trends --db WORK overview DRAFT.json

Use a separate migrated file. Example with illustrative measurement pins
for three comparable years at one house. Add a house and its events to
study breadth. Names in aliases refer to each event's local measurements.

    {"houses":["H"], "years":[2023,2024,2025], "season":"PF", "line":"RTW",
     "positioning":"women", "selection":"All years in the named synthetic series",
     "events":{
       "X":{"measurements":{"form":{"event_id":"X","namespace":"measurement",
         "kind":"measurement","revision":2}}},
       "Y":{"measurements":{"form":{"event_id":"Y","namespace":"measurement",
         "kind":"measurement","revision":4}}},
       "Z":{"measurements":{"form":{"event_id":"Z","namespace":"measurement",
         "kind":"measurement","revision":6}}}},
     "gaps":[],
     "questions":{"skirt":{"aliases":{"X":"form","Y":"form","Z":"form"}}}}

House, season, line, positioning and year come from the registered events.
List every target year in order. For a missing show add a gap object with
house, year and reason instead of an event. For a missing measurement in
an otherwise included event give the question an unmeasured object mapping
event ID to reason. Use scenarios keyed by local alias inside an event when
eligibility is disputed. Per question, optional robustness.families maps
assumption names to event IDs and lists of appearances to omit.

All searches are exploratory. Record additional earlier searches under
prior_searches as a list of objects with questions, houses, years and reason.
Use overview to recheck the draft and inspect the latest season across all
questions, including changes in house participation and weighting conflicts.
Every submitted question returns a separate panel and findings. Read its
history, spread, distinctiveness and robustness together. Trace each cell
to datasets[event_id].questions[alias] and sources[event_id]. The draft
is an internal operator record. A replay checks consistency with this plan,
current evidence and code. It cannot certify a complete search history,
rights, independence, validation, or a trend outside the named frame.
"""

from .. import collection, evidence, runs
from ..observations.storage import atomic, dump, text
from ..synthesis.replay import digest, distinct_ids, snapshot
from ..visual.adapters import fields
from .contract import contrast

__all__ = ["analyze", "recheck", "overview"]
FRAME = ("houses", "years", "season", "line", "positioning", "selection", "gaps")


def _search(plan):
    fields(plan, {*FRAME, "events", "questions"}, {"prior_searches"})
    if not isinstance(plan["gaps"], list):
        raise ValueError("List any gaps by house and year")
    for key in ("events", "questions"):
        if not isinstance(plan[key], dict) or not plan[key]:
            raise ValueError("Supply a nonempty mapping for " + key)
        text(*plan[key])
    prior = plan.get("prior_searches", [])
    if not isinstance(prior, list):
        raise ValueError("List earlier searches explicitly")
    for entry in prior:
        fields(entry, {"houses", "years", "questions", "reason"})
        text(entry["reason"])
        years = entry["years"]
        if (not distinct_ids(entry["houses"]) or not distinct_ids(entry["questions"])
                or not isinstance(years, list) or not years
                or any(type(y) is not int or y <= 0 for y in years)
                or years != sorted(set(years))):
            raise ValueError("Supply the named houses, questions and ordered years of each prior search")
    return dict(mode="exploratory", frame={k: plan[k] for k in FRAME},
                questions=sorted(plan["questions"]), prior_searches=prior,
                limitations=["Earlier searches are self-reported. No independent confirmation was tested.",
                             "Repeated aliases, related designs and repeated houses are not replications."])


def _contexts(db, events):
    datasets, sources = {}, {}
    for event, spec in events.items():
        fields(spec, {"measurements"}, {"scenarios"})
        if not isinstance(spec.get("scenarios", {}), dict):
            raise ValueError("Specify scenarios by measurement alias")
        datasets[event] = collection.build(db, event, **spec)
        sources[event] = evidence.registry(db, event)["sources"]
    return datasets, sources


def _panel(name, spec, frame, datasets, sources):
    from . import selection

    fields(spec, {"aliases"}, {"unmeasured", "robustness"})
    aliases, absent = spec["aliases"], spec.get("unmeasured", {})
    if (not isinstance(aliases, dict) or not aliases or not isinstance(absent, dict)
            or aliases.keys() & absent.keys() or aliases.keys() | absent.keys() != datasets.keys()):
        raise ValueError("Account for every event once with an alias or an unmeasured reason")
    text(*aliases.values(), *absent.values())
    gaps = list(frame["gaps"])
    for event, reason in absent.items():
        metadata = datasets[event]["event"]
        gaps.append(dict(house=metadata["house"], year=metadata["year"], reason=reason))
    request = dict(frame, question=name, aliases=aliases, gaps=gaps)
    panel = selection.prepare({e: datasets[e] for e in aliases}, request)
    panel["unmeasured"] = absent
    for house in panel["houses"]:
        for year in panel["years"]:
            cell = panel["cells"][house][str(year)]
            event = cell["event_id"]
            if event is None:
                continue
            data = datasets[event]
            q = data["questions"][aliases[event]]
            if (cell["alias"] != aliases[event] or cell["scenario"] != q["scenario"]
                    or dump(cell["pin"]) != dump(q["pin"])):
                raise ValueError("Historical cell disagrees with its measurement")
            payload = q["payload"]
            cell.update(event=data["event"], registered=len(data["appearances"]),
                        verified_total=data["event"]["verified_total"], sources=sources[event],
                        reports=payload["reports"], inputs=payload["inputs"],
                        basis=payload["basis"], feature_id=payload["feature_id"], level=payload["level"])
    return panel


def _distinctiveness(panel, history, checks):
    """Keep persistence separate from a difference relative to matched peers."""
    result = {}
    for house, path in history["houses"].items():
        if path["pattern"] != "persistent":
            continue
        peers = {}
        for peer in panel["houses"]:
            if peer != house:
                peers[peer] = {str(y): contrast(panel["cells"][peer][str(y)], panel["cells"][house][str(y)])
                               for y in panel["years"]}
        directions = {delta["direction"] for series in peers.values() for delta in series.values()}
        cautions = sorted({item["code"] for item in checks["flags"]})
        concerns = sorted({item["code"] for item in checks["flags"] if item["material"]})
        if not peers or len(panel["years"]) < 3:
            reading = "insufficient"
        elif concerns or directions & {"withheld", "unresolved"}:
            reading = "unresolved"
        elif directions == {"higher"}:
            reading = "consistently_higher_in_panel"
        else:
            reading = "not_consistently_higher"
        result[house] = dict(assessment=reading, house_minus_peer_pp=peers, cautions=cautions,
                             material_flags=concerns,
                             scope="Selected houses and seasons only. Distinctiveness and design "
                                   "meaning require historical and visual review.")
    return result


def _run(panel, options):
    from . import findings, history, robustness, spread

    paths = history.analyze(panel)
    breadth = spread.analyze(panel)
    checks = robustness.analyze(panel, options)
    draft = findings.summarize(panel, paths, breadth, checks, {})
    return dict(panel=panel, history=paths, spread=breadth, robustness=checks, findings=draft,
                distinctiveness=_distinctiveness(panel, paths, checks))


@atomic
def _analyze(db, plan):
    search = _search(plan)
    datasets, sources = _contexts(db, plan["events"])
    results = {}
    used = set()
    for name, spec in plan["questions"].items():
        panel = _panel(name, spec, search["frame"], datasets, sources)
        for event, alias in spec["aliases"].items():
            used.add((event, alias))
        results[name] = _run(panel, spec.get("robustness", {}))
    if used != {(e, a) for e, data in datasets.items() for a in data["questions"]}:
        raise ValueError("Include each supplied measurement in the recorded search")
    packet = snapshot(dict(status="draft", plan=plan, search=search, datasets=datasets,
                           sources=sources, results=results, software_version=runs.software_version(),
                           limitations=["Only measured units in the named historical panel are in scope.",
                                        "Classification ranges exclude systematic errors and omitted shows.",
                                        "A wider trend, house identity, adoption or forecast needs separate evidence.",
                                        "Source rights and reviewer independence require separate checks."]))
    packet["fingerprint"] = digest(packet)
    return packet


def analyze(db, plan):
    """Rebuild all measurements and all examined questions in one fresh snapshot."""
    if db.in_transaction:
        raise ValueError("Historical analysis requires a fresh read outside an existing transaction")
    try:
        return _analyze(db, snapshot(plan))
    except (TypeError, KeyError, IndexError, AttributeError) as exc:
        raise ValueError("Malformed historical plan or evidence ledger") from exc


def recheck(db, draft):
    """Reject edited arguments, cases or claims that disagree with full replay."""
    draft = snapshot(draft)
    if not isinstance(draft, dict) or "plan" not in draft:
        raise ValueError("Supply the original historical draft")
    current = analyze(db, draft["plan"])
    if dump(current) != dump(draft):
        raise ValueError("Historical draft differs from current evidence, software or replayed results")
    return current


def overview(db, draft):
    """Replay before projecting a short index. Keep the original for evidence and cases."""
    from ._overview import project

    return project(recheck(db, draft))
