"""D44, D63–68 and D153–168 sensitivity for a fixed pair of collections.

Pass a freshly aligned pair. Use a common question name, for example::

    from runway_core.compare import sensitivity
    row = sensitivity.analyze(pair, {"question": "skirt"})["results"][0]
    selected = row["summary"]["contrast"]
    all_named = row["summary"]["envelope"]

Each side's named eligibility ledgers are local. alternatives crosses every
left report with every right report for this one question. The envelope
uses the most extreme right-minus-left percentage point differences. If
any combination is unavailable it has no overall bounds. possible_directions
allows every unresolved member count from zero through U within each report.
relation distinguishes a guaranteed difference from its direction. These
are conditional possibilities, not an exhaustive list of defensible rosters.
The row's appearance pointers refer to selected measurements only. A look
with several measured units can belong to more than one pointer list.

All further checks are optional. Examples with synthetic assumptions::

    {"question":"skirt", "families":{"narrow":{"left":["a","b"]},
        "broader":{"left":["a","b","c"]}, "other":{"right":["b","d"]}}}
    {"question":"skirt", "orders":{
        "left":[{"kind":"reconciled","name":"walk"}],
        "right":[{"kind":"reconciled","name":"walk"},
                 {"kind":"hypothetical","name":"swap","positions":["b","a","c"],
                  "basis":"Test a disputed opening pair"}]}}
    {"question":"skirt", "margins":{"lower_pp":-2,"upper_pp":3,
        "predeclared":true,"justification":"Synthetic visual reference cases A and B"}}

Each family hypothesis names one or both event-local groups to omit. Overlap
between hypotheses is allowed. No membership or design identity is inferred.
Orders require sequence.with_orders on both datasets and Phase 6 scenario
lists. Use the side's local alias in hypothetical assignments. To examine
another eligibility selection in sequence, rebuild and reattach the orders.
Neither check enters the original envelope or margin comparison. Margins
are caller assumptions in percentage points. There is no project default.
The calling workflow owns current database checks and replay.
"""

from hashlib import sha256
import json
from pathlib import Path

from ...observations.storage import dump, text
from ._alternatives import families, orders
from ._ranges import SIDES, check_margins, summarize

__all__ = ["analyze"]

METHOD = "sensitivity-v1/sha256:" + sha256(dump({
    p.name: sha256(p.read_bytes()).hexdigest()
    for p in Path(__file__).parent.glob("*.py")}).encode()).hexdigest()


def _questions(pair, match):
    from ...dependencies import _revision

    if pair["left"]["event_id"] == pair["right"]["event_id"]:
        raise ValueError("Expected distinct events")
    questions = {}
    for side in SIDES:
        data = pair[side]
        q = questions[side] = data["questions"][match[side]]
        _revision(q["pin"], data["event_id"], "measurement", "measurement")
        if (q["current"] is not True or q["payload"]["stage"] != "adjudication"
                or q["payload"]["event_id"] != data["event_id"]):
            raise ValueError("Use current adjudication measurements for these events")
    a, b = (questions[s]["payload"] for s in SIDES)
    # Rule revision numbers are local. Alignment checks the actual definitions.
    if any(a[k] != b[k] for k in ("feature_id", "methodology", "unit", "basis",
                                  "target_unit", "level", "qualifier", "value")):
        raise ValueError("Incompatible measures")
    return questions


def _ledger(dataset, alias, question):
    # Recheck even the unselected assignments against the frozen Phase 5 inputs.
    from ...measurement.counts import _report

    frame = dataset["rosters"][alias]["payload"]
    payload = question["payload"]
    ledgers = {}
    for name, report in sorted(payload["reports"].items()):
        text(name)
        if dump(report) != dump(_report(frame, payload["inputs"], report["assignment"])):
            raise ValueError("Inconsistent eligibility report")
        detail = {k: report[k] for k in ("assignment", "counts", "members", "exclusions",
                                         "gaps", "withheld_reason")}
        detail["excluded_slots"] = [{k: slot[k] for k in ("slot_id", "appearance_id",
                                                           "target_id", "exclusion")}
                                    for slot in report["opportunities"] if slot["exclusion"]]
        ledgers[name] = detail
    return ledgers


def _population(data, report):
    total = data["event"]["verified_total"]
    looks = set(data["appearances"])
    return dict(event_id=data["event_id"], registered=len(looks), verified_total=total,
                unregistered=total - len(looks) if total is not None and total >= len(looks) else None,
                total_conflict=total is not None and total < len(looks),
                sequence_gaps=data["event"]["sequence_gaps"],
                without_members=sorted(looks - {m["appearance_id"] for m in report["members"]}))


def _pointers(reports):
    roles = {name: {} for name in ("support", "counterexamples", "unresolved")}
    for side, report in reports.items():
        cases = {name: set() for name in roles}
        for m in report["members"]:
            if m["status"] == "not_applicable":
                continue
            role = {"present": "support", "absent": "counterexamples"}.get(m["status"], "unresolved")
            cases["unresolved" if report["withheld_reason"] else role].add(m["appearance_id"])
        for name, ids in cases.items():
            roles[name][side] = sorted(ids)
    return roles


def _analyze(pair, request):
    if (not isinstance(request, dict) or set(request) - {"question", "families", "orders", "margins"}
            or json.loads(dump(request)) != request):
        raise ValueError("Expected one sensitivity request in finite JSON")
    name = request.get("question")
    text(name)
    match = pair["matches"].get(name)
    if not match or match["status"] != "comparable":
        raise ValueError("Expected a comparable aligned question")
    questions = _questions(pair, match)
    pins = [q["pin"] for q in questions.values()]
    selected = {s: q["scenario"] for s, q in questions.items()}
    ledgers = {s: _ledger(pair[s], match[s], q) for s, q in questions.items()}
    chosen = {s: ledgers[s][selected[s]] for s in SIDES}
    counts = {s: {key: r["counts"] for key, r in ledgers[s].items()} for s in SIDES}
    summary = summarize(counts, selected)
    envelope = summary["envelope"]
    limits = [
        *pair["limitations"], *match["cautions"],
        "Right minus left in percentage points for the two registered populations only. "
        "Uncaptured looks are outside the bounds.",
        "Every named eligibility combination is examined for this question alone. "
        "Classification limits assume correct accepted labels and allow unresolved members "
        "to vary freely. Intermediate differences need not be attainable.",
        "Measurement error and shared bias are uncalibrated. Independent review, design relevance "
        "and meaningful stability remain unverified.",
        "Repeated designs can contribute multiple appearances. No sampling model, significance "
        "test, causal explanation, trend or generalization is supported."
    ]
    if envelope["direction"] == "withheld":
        limits.append("At least one eligibility comparison is empty or withheld. "
                      "Only available individual scenarios have bounds.")
    summary.update(unit=questions["left"]["payload"]["unit"], order="right minus left",
                   ledgers=ledgers, population={s: _population(pair[s], chosen[s]) for s in SIDES},
                   stability=dict(status="unsupported"),
                   offset_to_zero_pp=None)
    if envelope["direction"] in ("higher", "lower"):
        # A differential shift of this size touches zero at the nearest extreme.
        summary["offset_to_zero_pp"] = -min(envelope["bounds_pp"], key=abs)
        limits.append("The offset to zero is a signed hypothetical correction to the contrast "
                      "that removes the common direction at the nearest limit.")
    if "margins" in request:
        summary["stability"].update(check_margins(request["margins"], envelope))
    if "families" in request:
        summary["families"] = families(pair, request["families"], ledgers, selected)
        limits.append("Family omissions change the population under supplied membership assumptions. "
                      "They cannot establish distinct design prevalence.")
    if "orders" in request:
        summary["orders"] = orders(pair, request["orders"], match, pins)
        limits.append("Placement checks apply to the selected roster only. Hypothetical orders "
                      "and source ranks cannot establish runway adjacency.")
    status = "exploratory" if "orders" in request or "families" in request else "descriptive"
    if envelope["direction"] == "withheld":
        status = "withheld"
    limits = list(dict.fromkeys(limits))
    row = dict(module="sensitivity", kind="sensitivity", method=METHOD, request=request,
               question_ids=[name], pins=pins, status=status, summary=summary, limitations=limits,
               **_pointers(chosen))
    row["id"] = "sensitivity:" + sha256(dump(row).encode()).hexdigest()
    return json.loads(dump(dict(results=[row], limitations=limits)))


def analyze(pair, request):
    """Return one replayable row. Reject blocked or incompatible requests."""
    try:
        return _analyze(pair, request)
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed sensitivity request or aligned snapshot") from exc
