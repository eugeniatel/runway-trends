"""Read-only drafts for the fictional walk, named pair and six-show panel."""

from runway_core import compare, trends
from runway_core.collection import workflow


QUESTIONS = ["open", "split"]


def analyze(db, pins):
    """Keep all three original packets for replay after reopening the work file."""
    new = dict(event_id="A-2025", measurements=pins["A-2025"])
    peer = dict(event_id="B-2025", measurements=pins["B-2025"])
    jobs = [dict(module="composition", request=dict(question=q)) for q in QUESTIONS]
    jobs.extend([
        dict(module="cooccurrence", request=dict(left="open", right="split", unit="appearance")),
        dict(module="sequence", request=dict(questions=["open"],
             scenarios=[dict(name="walk", kind="reconciled")]))])
    collection = workflow.analyze(db, dict(new, analyses=jobs, synthesis=dict(dominance=QUESTIONS)))
    pair = compare.analyze(db, dict(left=peer, right=new,
        matches={q: dict(left=q, right=q) for q in QUESTIONS}))
    history = trends.analyze(db, dict(
        houses=["A", "B"], years=[2023, 2024, 2025], season="PF", line="RTW", positioning="women",
        selection="All six fictional shows in the rehearsal, including the new arrival.", gaps=[],
        events={event: dict(measurements=measurements) for event, measurements in pins.items()},
        questions={q: dict(aliases={event: q for event in pins}) for q in QUESTIONS}))
    return dict(collection=collection, pair=pair, history=history)


def _counts(row):
    return {key: row[key] for key in ("present", "absent", "unresolved", "eligible",
                                      "minimum", "maximum", "resolved_share", "coverage")}


def _collection(packet):
    sections = packet["sections"]
    if any(row["status"] != "bounded_draft" for row in packet["results"]):
        raise ValueError("Expected supported synthetic collection findings")
    support = {row["id"]: row["support"] for row in packet["results"]}
    joint, = sections["relationships"]
    sequence, = sections["internal_structure"]
    order, = sequence["orders"]
    if order["withheld_reason"]:
        raise ValueError(order["withheld_reason"])
    walk = sequence["measure"]["examined"][order["name"]]["features"]["open"]
    dominance, = sections["dominant_characteristics"]
    return dict(event_id=packet["event_id"], unit=joint["measure"]["unit"],
                **{r["question_id"]: _counts(r["counts"]) for r in sections["composition"]},
                overlap=dict(_counts(joint["measure"]["joint"]), looks=support[joint["finding_id"]]),
                dominance=dominance["status"],
                open_sequence=dict(order=order["kind"], positions=order["positions"],
                                   present_looks=support[sequence["finding_id"]],
                                   run_lengths=walk["run_lengths"], returns=walk["returns"]))


def _fraction(counts):
    fraction = f"{counts['present']}/{counts['eligible']}"
    if counts["unresolved"]:
        fraction += f" ({counts['unresolved']} unresolved)"
    return fraction


def _pair(packet):
    findings = packet["findings"]
    if findings["blocked_questions"]:
        raise ValueError("Both synthetic questions must be comparable")
    result = {side: event["event_id"] for side, event in findings["events"].items()}
    for row in sorted(findings["findings"], key=lambda item: item["question_ids"]):
        name, = row["question_ids"]
        result[name] = dict(left=_fraction(row["counts"]["left"]),
                            right=_fraction(row["counts"]["right"]), **row["contrast"])
    return result


def _history(result):
    statuses = {f["house"]: f["status"] for f in result["findings"]["findings"]}
    houses = {}
    for house, path in result["history"]["houses"].items():
        houses[house] = dict(counts=[_fraction(p["selected"]) for p in path["periods"]],
                             latest_change_pp=path["steps"][-1]["bounds_pp"], status=statuses[house])
    spread = result["spread"]
    frame = spread["periods"][-1]["frame"]
    weights = spread["transitions"][-1]["matched_weighting"]
    panel = dict(houses_present=f"{frame['present']}/{frame['n']}", breadth=spread["assessment"],
                 status=statuses[None], equal_house_pct=weights["later"]["equal_house"]["bounds_pct"],
                 equal_house_change_pp=weights["change"]["equal_house"]["bounds_pp"],
                 pooled_looks_change_pp=weights["change"]["pooled_looks"]["bounds_pp"],
                 material_flags=sorted({f["code"] for f in result["robustness"]["flags"] if f["material"]}))
    return dict(houses=houses, panel=panel)


def summary(packets):
    """Project already checked drafts for the console. The workflow replays them on a fresh connection."""
    history = packets["history"]
    return dict(collection=_collection(packets["collection"]), pair=_pair(packets["pair"]),
                history=dict(years=history["plan"]["years"],
                             **{q: _history(r) for q, r in history["results"].items()}),
                caveats=["Synthetic cues and reviewers. No independent performance evaluation.",
                         "Trait counts show positive looks over eligible looks. Bounds cover unresolved labels only.",
                         "Changes in percentage points compare right minus left or latest minus previous year.",
                         "Exploratory results for these shows alone cannot establish a wider trend or adoption."])
