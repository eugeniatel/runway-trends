"""Operator-only preparation for D42 and D178. All outputs are rehearsals.

On an explicit migrated work connection, before releasing any review packet::

    trial = freeze(db, "E", tasks=[{
        "roster": dependencies.population("E", roster_revision), "method": "cue-test"}],
        protocol={"selection": "representative", "blind": 2, "calibration": 0},
        exposure=exposure, seed="trial-1", author="operator", reason="synthetic check")
    checked = recheck(db, trial["run_id"])
    pins = checked["prediction_pins"]

Supply the actual exposure declarations described in evaluation.design.
The run locks all tasks on a common sample together. Use evaluation.review_packet
for permitted tokens. Never send an operator record to a blind reviewer.
To reserve calibration and blind groups, start with partition="calibration"
then use freeze_blind on its run ID without drawing again. The task, method
and split stay fixed. A separately revised method needs its own plan.
After simulated references, pass one saved audit pin per task to report().
An off-roster reference check supplements the frozen task denominators.

Retain the run ID. Recheck against the same build and database before reuse.
Historical runs.status alone cannot indicate current support. To change a
plan, create a new one subject to the existing prior-use restrictions.
"""

from .. import dependencies, measurement, runs
from ..collection import _check_database
from ..observations.definitions import EDITION
from ..observations.storage import atomic, text
from ..synthesis.replay import digest, snapshot
from ..visual.adapters import fields

__all__ = ["freeze", "freeze_blind", "recheck", "review_packet", "report"]

_SCOPE = "D42 whole-look rehearsal v1"
_STEP = "freeze_sample_and_predictions"
_DESIGN = ("assignments", "selection", "unseen_designs", "whole_sequences")


def _checked(db, event, pin, kind):
    revision = dependencies._revision(pin, event, "measurement", kind)
    row = measurement.detail(db, event, revision)
    if row["pin"] != pin or not row["current"]:
        raise ValueError(f"Stale or incompatible {kind} pin")
    return row


def _begin(db):
    if db.in_transaction:
        raise ValueError("Use a fresh work connection outside a transaction")
    _check_database(db)


def _lock(work, event_id, allocation, splits, partition, author, reason):
    from .permissions import permissions

    revisions = measurement.freeze_joint_predictions(
        work, event_id, splits, partition=partition, author=author, reason=reason)
    pins = [dependencies.measurement(event_id, n, kind="predictions") for n in revisions]
    return dict(allocation=allocation, prediction_pins=pins, permissions=permissions(work, event_id, pins))


def freeze(db, event_id, *, tasks, protocol, exposure, seed, author, reason, partition="blind"):
    """Atomically allocate and lock one partition. Identical retries recheck the old lock."""
    from . import design

    _begin(db)
    text(event_id, author, reason)
    settings = snapshot(dict(tasks=tasks, protocol=protocol, exposure=exposure, seed=seed,
                             author=author, reason=reason, partition=partition))
    if partition not in ("blind", "calibration") or not isinstance(tasks, list) or not tasks:
        raise ValueError("Specify a nonempty task list and a review partition")
    if not isinstance(protocol, dict) or not isinstance(exposure, dict):
        raise ValueError("Expected a sampling protocol and exposure declarations")
    for task in tasks:
        fields(task, {"roster", "method"}, {"scoring"})
        text(task["method"])
        _checked(db, event_id, task["roster"], "roster")
    manifest = dict(collection=event_id, scope=_SCOPE, software_version="auto",
                    input_version=digest(settings), method_version=EDITION, models={},
                    sources={"rosters": digest([t["roster"] for t in tasks])},
                    settings=settings, steps=[_STEP])
    run_id = runs.start(db, manifest)

    def lock(work):
        allocation = design.allocate(work, event_id, protocol, exposure, seed)
        selected = {k: allocation[k] for k in _DESIGN}
        splits = [measurement.freeze_split(work, event_id, f"{run_id}/{i}",
            roster_revision=t["roster"]["revision"], method=t["method"], scoring=t.get("scoring"),
            author=author, reason=reason, **selected) for i, t in enumerate(tasks)]
        return _lock(work, event_id, allocation, splits, partition, author, reason)

    runs.perform(db, run_id, _STEP, lock)
    return recheck(db, run_id)


def freeze_blind(db, run_id, *, author, reason):
    """Lock the originally reserved blind groups after a calibration rehearsal."""
    text(author, reason)
    original = _load(db, run_id)
    manifest = original["manifest"]
    if manifest["settings"]["partition"] != "calibration":
        raise ValueError("Start from a calibration run with reserved blind groups")
    settings = dict(manifest["settings"], partition="blind", calibration_run=run_id,
                    author=author, reason=reason)
    key = runs.start(db, dict(manifest, settings=settings, input_version=digest(settings)))

    def lock(work):
        prior = _inspect(work, original)
        event = prior["event_id"]
        splits = [_checked(work, event, p, "predictions")["parent"] for p in prior["prediction_pins"]]
        return _lock(work, event, prior["allocation"], splits, "blind", author, reason)

    runs.perform(db, key, _STEP, lock)
    return recheck(db, key)


def _load(db, run_id):
    _begin(db)
    state = runs.status(db, run_id)
    manifest = state["manifest"]
    if (manifest["scope"] != _SCOPE or manifest["steps"] != [_STEP]
            or state["status"] != "completed" or manifest["method_version"] != EDITION
            or manifest["software_version"] != runs.software_version()
            or manifest["input_version"] != digest(manifest["settings"])):
        raise ValueError("Need a completed D42 lock from the current build")
    return state


@atomic
def _inspect(db, state):
    from .design._frame import read_frame
    from .permissions import permissions

    manifest, key = state["manifest"], state["run_id"]
    event, plan = manifest["collection"], manifest["settings"]
    record = state["completed"][_STEP]
    allocation, pins = record["allocation"], record["prediction_pins"]
    if allocation["event_id"] != event or len(plan["tasks"]) != len(pins) or not pins:
        raise ValueError("Evaluation lock and declared tasks differ")
    rows = [_checked(db, event, p, "predictions") for p in pins]
    if permissions(db, event, pins) != record["permissions"]:
        raise ValueError("Stale source or derivative permissions")
    # The Phase 5 split records views. A new shared capture or family link
    # can invalidate the draw without changing a single matched view.
    # Preserve the original exposure ledger. Opening packets and recording
    # references after the freeze are expected and must not cause a redraw.
    frame = allocation["frame"]
    live = read_frame(db, event, plan["protocol"], plan["exposure"])
    if (allocation["frame_hash"] != digest(frame) or
            any(frame.get(k) != v for k, v in live.items() if k not in {"history", "readings", "opened"})):
        raise ValueError("Stale sampling frame. Reassess the linked groups")
    origin = plan.get("calibration_run", key)
    splits = [row["parent"] for row in rows]
    for i, (task, row) in enumerate(zip(plan["tasks"], rows)):
        split = _checked(db, event, row["parent_pin"], "split")
        if (split["name"] != f"{origin}/{i}" or split["parent_pin"] != task["roster"]
                or row["payload"]["joint_split_revisions"] != splits
                or row["payload"]["method"] != task["method"]
                or row["payload"]["partition"] != plan["partition"]
                or any(split["payload"][k] != allocation[k] for k in _DESIGN)):
            raise ValueError("Frozen sample, task or order changed")
    return dict(record, event_id=event, run_id=key, status="rehearsal", partition=plan["partition"],
                limitations=["Operator use only. Exposure is declared. No independent validation."])


def recheck(db, run_id):
    """Recheck all pins including current rights even on a cached run."""
    return _inspect(db, _load(db, run_id))


def review_packet(db, run_id, appearance_id, *, reviewer):
    """Recheck the entire allocation and issue only the reader's opaque tokens."""
    return _packet(db, _load(db, run_id), appearance_id, reviewer)


@atomic
def _packet(db, state, appearance_id, reviewer):
    trial = _inspect(db, state)
    # Joint tasks share a single appearance packet. The prediction ID stays
    # inside the operator workflow so the reviewer does not see the tasks.
    first = trial["prediction_pins"][0]
    return measurement.review_packet(db, trial["event_id"], first["revision"], appearance_id,
                                     reviewer=reviewer)


def report(db, run_id, audit_pins, *, inventory=None, links=None):
    """Check the full set of task audits and optional whole-look record in one read."""
    return _report(db, _load(db, run_id), audit_pins, inventory, links)


@atomic
def _report(db, state, audit_pins, inventory, links):
    from . import reliability

    trial = _inspect(db, state)
    event, pins = trial["event_id"], trial["prediction_pins"]
    if not isinstance(audit_pins, list) or len(audit_pins) != len(pins):
        raise ValueError("Supply exactly one saved audit for each jointly frozen task")
    for pin, expected in zip(audit_pins, pins):
        if _checked(db, event, pin, "audit")["parent_pin"] != expected:
            raise ValueError("Audit does not match the frozen task in this position")
    if (inventory is None) != (links is None):
        raise ValueError("Supply inventory and links together")
    summary = reliability.summarize(db, event, audit_pins, {"allocation": trial["allocation"]})
    reference_check = None
    if inventory is not None:
        from . import reference
        reference_check = reference.reconcile(db, event, pins, inventory, links)
    else:
        trial["limitations"].append("No whole-look reference supplied. Off-roster recall is unknown.")
    return dict(trial, audit_pins=snapshot(audit_pins), reliability=summary, reference=reference_check)
