"""Compare two named collections in one read-only work-database snapshot.

    python3 -B -m runway_core.compare --db WORK analyze PLAN.json
    python3 -B -m runway_core.compare --db WORK recheck DRAFT.json

Example plan using illustrative typed pins. Replace both with current revisions.

    {"left": {"event_id": "A", "measurements": {"forms": {
        "namespace": "measurement", "kind": "measurement", "event_id": "A", "revision": 2}}},
     "right": {"event_id": "B", "measurements": {"forms": {
        "namespace": "measurement", "kind": "measurement", "event_id": "B", "revision": 4}}},
     "matches": {"skirt": {"left": "forms", "right": "forms"}},
     "analyses": [{"module": "measures", "request": {"question": "skirt"}}]}

Each side can add scenarios by alias, orders=true and typed transitions.
Match questions explicitly even if local names agree. Omit analyses to run
prevalence for every comparable match. A prevalence result automatically
includes a sensitivity check across the submitted eligibility alternatives.
See measures, patterns and sensitivity for other requests. Optional findings
holds the settings for findings.summarize. Inspect findings, limitations,
pair.matches and both event-specific case ledgers before using any contrast.

The draft includes the operator's evidence and source permissions. No media
are read. A replay establishes consistency with the supplied plan, software
and current records. It does not authenticate the plan or grant permission,
reviewer independence, generalizability or approval to publish.
"""

from importlib import import_module

from .. import collection, evidence, runs
from ..observations.storage import atomic, dump, text
from ..synthesis.replay import _check_pin, digest, snapshot
from ..visual.adapters import fields

__all__ = ["analyze", "recheck"]
SIDES = ("left", "right")
PRODUCERS = ("measures", "patterns", "sensitivity")


def _dataset(db, spec):
    fields(spec, {"event_id", "measurements"}, {"scenarios", "orders", "transitions"})
    if type(spec.get("orders", False)) is not bool or not isinstance(spec.get("scenarios", {}), dict):
        raise ValueError("Expected boolean orders and an object of scenarios")
    data = collection.build(db, spec["event_id"], spec["measurements"], scenarios=spec.get("scenarios"))
    if "transitions" in spec:
        from ..families import with_transitions
        data = with_transitions(db, data, spec["transitions"])
    if spec.get("orders"):
        from ..sequence import with_orders
        data = with_orders(db, data)
    return data


def _dispatch(db, pair, job, checked):
    fields(job, {"module", "request"})
    name, request = job["module"], job["request"]
    if name not in PRODUCERS or not isinstance(request, dict):
        raise ValueError("Choose measures, patterns or sensitivity and supply a request object")
    producer = import_module("." + name, __name__)
    output = snapshot(producer.analyze(pair, snapshot(request)))
    if not output["results"]:
        raise ValueError("No comparison results from " + name)
    text(*output["limitations"])
    events = {pair[side]["event_id"]: pair[side] for side in SIDES}
    for row in output["results"]:
        if row["module"] != name or dump(row["request"]) != dump(request):
            raise ValueError("Comparison result disagrees with its request")
        for pin in row["pins"]:
            event = pin["event_id"]
            if event not in events or (pin["kind"] == "order" and "orders" not in events[event]):
                raise ValueError("Missing event or order context for dependency")
            key = dump(pin)
            if key not in checked:
                _check_pin(db, event, pin)
                checked.add(key)
    return output


def _jobs(pair, plan):
    if "analyses" in plan:
        if not isinstance(plan["analyses"], list) or not plan["analyses"]:
            raise ValueError("Supply at least one analysis or omit analyses")
        return plan["analyses"]
    return [dict(module="measures", request=dict(question=name))
            for name, match in sorted(pair["matches"].items()) if match["status"] == "comparable"]


@atomic
def _analyze(db, plan):
    from . import alignment, findings

    fields(plan, {"left", "right", "matches"}, {"analyses", "findings"})
    if not isinstance(plan.get("findings", {}), dict):
        raise ValueError("Expected findings options")
    left, right = (_dataset(db, plan[side]) for side in SIDES)
    if left["event_id"] == right["event_id"]:
        raise ValueError("Choose two distinct events")
    pair = alignment.align(left, right, plan["matches"])
    sources = {side: evidence.registry(db, pair[side]["event_id"])["sources"] for side in SIDES}
    results, checked = [], set()
    limitations = list(pair["limitations"]) + [
        "Contrasts describe the two named events. Positive differences mean higher on the right.",
        "Source permissions are recorded separately. This draft authorizes no new use.",
        "Selected scenarios are conditional. Check the sensitivity ranges and unresolved cases."]

    def run(job):
        output = _dispatch(db, pair, job, checked)
        results.extend(output["results"])
        limitations.extend(output["limitations"])

    for job in _jobs(pair, plan):
        run(job)
    # A single selected denominator can reverse the comparison. Require the
    # full named alternatives even when the user asks only for prevalence.
    requested = {r["question_ids"][0] for r in results if r["kind"] == "prevalence"
                 and pair["matches"][r["question_ids"][0]]["status"] == "comparable"}
    covered = {r["question_ids"][0] for r in results if r["kind"] == "sensitivity"}
    for name in sorted(requested - covered):
        run(dict(module="sensitivity", request=dict(question=name)))

    # summarize also checks case membership, measured counts, cross-event
    # measurement pins, repeated IDs and blocked questions before drafting.
    summary = findings.summarize(pair, results, plan.get("findings", {}))
    packet = snapshot(dict(status="draft", software_version=runs.software_version(),
                           plan=plan, pair=pair, sources=sources, results=results,
                           limitations=list(dict.fromkeys(limitations)), findings=summary))
    packet["fingerprint"] = digest(packet)
    return packet


def analyze(db, plan):
    """Start a fresh snapshot. Never use supplied statistics or drafts as inputs."""
    if db.in_transaction:
        raise ValueError("Comparison requires a fresh read outside an existing transaction")
    try:
        return _analyze(db, snapshot(plan))
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("Malformed comparison request or evidence ledger") from exc


def recheck(db, draft):
    """Repeat the entire plan and return the current draft only on exact agreement."""
    draft = snapshot(draft)
    if not isinstance(draft, dict) or "plan" not in draft:
        raise ValueError("Supply the original comparison draft")
    current = analyze(db, draft["plan"])
    if dump(current) != dump(draft):
        raise ValueError("Comparison differs from current evidence, software or replayed results")
    return current
