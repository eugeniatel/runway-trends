"""Recompute operator tasks and summary in one read snapshot."""

from collections import Counter, defaultdict
from pathlib import Path

from .. import db as database
from ..observations.storage import atomic, dump, text
from ..visual.adapters import digest
from .ledger import discoveries, scan_runs, scope_tasks
from .questions import question_tasks, roster_tasks
from .routing import apply_reviews, route
from .sources import opportunities, sources


def work_file(path):
    path = Path(path).resolve()
    if database.is_default_inventory(path):
        raise ValueError("Use a separate work database")
    return path


def _scopes(db, event, views, history, questions):
    # Sweep each registered configuration independently. A sole state-specific
    # walk doesn't imply a second, unspecified configuration.
    looks = {r[0] for r in db.execute(
        "SELECT appearance_id FROM evidence_appearances WHERE event_id=?", (event,))}
    pairs = {tuple(r) for r in db.execute(
        "SELECT appearance_id,state_id FROM evidence_states WHERE event_id=?", (event,))}
    pairs.update((v["appearance_id"], v["state_id"]) for v in views.values() if v["appearance_id"])
    pairs.update((r["appearance_id"], r["state_id"]) for r in history)
    pairs.update((q["appearance_id"], q["state_id"]) for q in questions
                 if q.get("basis") == "visual" and q["state_id"] is not None)
    pairs.update((k, None) for k in looks - {k for k, _ in pairs})
    return sorted(pairs, key=dump)


def _batch(task):
    """D43. Batch like work, never infer stakes or request an owner decision."""
    kind, status = task["kind"], task["status"]
    if task["complete"]:
        return "defer" if status in ("unresolved", "deferred") else "complete"
    if status in ("stale", "context_changed", "outstanding_review", "unsupported_origin"):
        return "reconcile"
    if kind in ("match", "sequence", "positions", "collection"):
        return "reconcile_sources"
    if kind == "views" or task.get("blocked") or status in ("limited", "blocked", "withheld"):
        return "seek_evidence"
    if kind == "mapping" and status == "provisional":
        return "method_review"
    if kind in ("proposal", "mapping"):
        return "map"
    if status == "needs_review":
        return "review"
    if status == "needs_adjudication":
        return "adjudicate"
    if status == "eligibility_unknown":
        return "eligibility"
    return "inspect"


def _summary(tasks, appearances):
    questions = [t for t in tasks if t["kind"] == "question"]
    pending = [t for t in tasks if not t["complete"]]
    return dict(appearances=len({a["appearance_id"] for a in appearances}),
                scopes=len(appearances), expected=len(tasks), attempted=sum(t["attempted"] for t in tasks),
                complete=len(tasks)-len(pending), outstanding=len(pending),
                by_kind=dict(Counter(t["kind"] for t in tasks)),
                outstanding_by_kind=dict(Counter(t["kind"] for t in pending)),
                outstanding_by_route=dict(Counter(t["route"] for t in pending)),
                omissions=dict(Counter(stage for q in questions for stage in q["omissions"])),
                adjudicated_by_status=dict(Counter(q["adjudicated_status"] for q in questions
                                                    if q["supported"])),
                unexamined_regions=sum(len(a["unexamined_regions"]) for a in appearances),
                questions=len(questions), scheduled=sum(q["scheduled"] for q in questions),
                observations_outside_plan=sum(q["outside_plan"] for q in questions),
                supported=sum(q["supported"] for q in questions),
                classifications_resolved=sum(q["classification_resolved"] for q in questions),
                adjudicated_unresolved=sum(q["adjudicated_status"] in
                                           ("indeterminate", "conflicting", "not_observable")
                                           for q in questions),
                excluded=sum(q["adjudicated_status"] == "not_applicable" for q in questions))


@atomic
def report(db, event_id, *, appearance_id=None):
    """Operator report with expected tasks, outstanding task IDs and whole-event source coverage."""
    text(event_id)
    for _, name, path in db.execute("PRAGMA database_list"):
        if name == "main" and path:
            work_file(path)
    coverage, views, tasks = sources(db, event_id)
    rules = dict(db.execute("SELECT feature_id,max(rule_revision) FROM obs_rules GROUP BY feature_id"))
    history, scans, plans, reviews = scan_runs(db, event_id, views, rules)
    targets = opportunities(db, event_id, views)
    mappings, expected = roster_tasks(db, event_id, targets, rules)
    questions = list(question_tasks(db, event_id, plans, expected, rules, views))
    tasks.extend(targets.values())
    tasks.extend(mappings)
    tasks.extend(questions)
    tasks.extend(discoveries(event_id, scans))
    apply_reviews(event_id, tasks, views, rules, reviews)
    appearances = []
    by_scope = defaultdict(list)
    for run in history:
        by_scope[run["appearance_id"], run["state_id"]].append(run)
    for scope in _scopes(db, event_id, views, history, questions):
        summary, checks = scope_tasks(event_id, *scope, views, by_scope[scope], scans[scope])
        appearances.append(summary)
        tasks.extend(checks)
    if appearance_id is not None:
        text(appearance_id)
        appearances = [a for a in appearances if a["appearance_id"] == appearance_id]
        if not appearances:
            raise ValueError("Unknown appearance")
        tasks = [t for t in tasks if t.get("appearance_id") == appearance_id]
        history = [r for r in history if r["appearance_id"] == appearance_id]
    tasks.sort(key=lambda t: (t.get("appearance_id", ""), t.get("state_id") or "",
                              t["kind"], t.get("zone", ""), t["task_id"]))
    if len({t["task_id"] for t in tasks}) != len(tasks):
        raise ValueError("Conflicting inspection task identifiers")
    batches = defaultdict(list)
    for item in tasks:
        item["route"] = _batch(item)
        if not item["complete"]:
            group = [item.get(k) for k in ("kind", "route", "zone", "term", "feature_id",
                                           "feature", "rule_revision", "basis", "qualifier", "family_id")]
            item["batch_id"] = digest([event_id, group])
            batches[item["batch_id"]].append(item["task_id"])
        item["input_digest"] = digest(item)
    return dict(event_id=event_id, appearance_id=appearance_id,
                summary=_summary(tasks, appearances), appearances=appearances, runs=history,
                tasks=tasks, queue=[t["task_id"] for t in tasks if not t["complete"]],
                event_views=views, event_coverage=coverage, batches=dict(batches))


def review_queue(db, event_id, *, appearance_id=None):
    """Return only outstanding operator tasks. Never use as a blind packet."""
    data = report(db, event_id, appearance_id=appearance_id)
    return [t for t in data["tasks"] if not t["complete"]]


def review_discovery(db, event_id, task_id, *, input_digest, based_on, reviewer, origin,
                     reason, decision, status=None, missing=None, question=None, author=None, views=None,
                     observation_revision=None):
    """Record supplied routing only. Use decision plan, link, defer or reopen.

    For plan supply an author and one 4A question with explicit entity,
    rule, zone and side. Optionally add a list of pinned views. For link
    pin an existing scoped observation_revision. For defer supply an unresolved D38
    status and missing evidence. For all decisions pin the proposal's
    input_digest and review_revision (based_on). No model or media I/O.
    """
    text(event_id, task_id, input_digest, reviewer, reason)
    data = report(db, event_id)
    item = next((t for t in data["tasks"] if t["task_id"] == task_id and t["kind"] == "proposal"), None)
    if not item or input_digest != item["input_digest"] or type(based_on) is not int or (
            based_on != item["review_revision"]):
        raise ValueError("Missing or stale discovery. Refresh the report.")
    return route(db, event_id, item, data["tasks"], observation_revision=observation_revision,
                 reviewer=reviewer, origin=origin, reason=reason,
                 decision=decision, status=status, missing=missing, question=question,
                 author=author, views=views)
