"""Read-only collection plan for a migrated work database.

    python3 -B -m runway_core.collection --db WORK analyze plan.json

    {"event_id": "E", "measurements": {"opening": {
      "namespace": "measurement", "kind": "measurement", "event_id": "E", "revision": 2}},
     "analyses": [{"module": "composition", "request": {"question": "opening"}}]}

Supply the exact typed measurement pins, optional eligibility scenarios and
one or more analysis requests. See the individual producers for request fields.
Set orders=true for order-aware discovery. Sequence always adds order evidence.
For witnessed changes supply transitions as typed transformation pins.
Optional synthesis holds dominance, challenges and search history. The output
is a synthesis.verify packet. Inspect each finding's status, limitations and
replay before using it. No work file changes or approvals are made.
"""

from . import build
from .. import synthesis
from ..synthesis.replay import dispatch, snapshot
from ..visual.adapters import fields


def analyze(db, plan):
    """Run the stated analyses, then independently re-read their live inputs."""
    if db.in_transaction:
        raise ValueError("Start analysis outside an existing transaction")
    plan = snapshot(plan)
    fields(plan, {"event_id", "measurements", "analyses"},
           {"scenarios", "transitions", "orders", "synthesis"})
    jobs, notes = plan["analyses"], plan.get("synthesis", {})
    fields(notes, set(), {"dominance", "challenges", "history"})
    if not isinstance(jobs, list) or not jobs:
        raise ValueError("Supply at least one analysis")
    for job in jobs:
        fields(job, {"module", "request"})
        if not isinstance(job["module"], str) or not isinstance(job["request"], dict):
            raise ValueError("Each analysis needs a module name and request object")
    if type(plan.get("orders", False)) is not bool:
        raise ValueError("Expected an explicit boolean for orders")
    dataset = build(db, plan["event_id"], plan["measurements"], scenarios=plan.get("scenarios"))
    if "transitions" in plan:
        from ..families import with_transitions
        dataset = with_transitions(db, dataset, plan["transitions"])
    if plan.get("orders") or any(job["module"] == "sequence" for job in jobs):
        from ..sequence import with_orders
        dataset = with_orders(db, dataset)

    rows = []
    for job in jobs:
        response = dispatch(dataset, job["module"], job["request"])
        if not response["results"]:
            raise ValueError("No results from " + job["module"])
        rows.extend(response["results"])
    return synthesis.verify(db, dataset, dict(notes, results=rows))
