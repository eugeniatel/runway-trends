"""Source positions, D36 coverage and current evidence for each opportunity."""

from collections import defaultdict

from .. import evidence
from ..observations.storage import rows
from ..visual.media import view_binding
from .core import select, task


def _unique_sequence(views, orders):
    """A precedes B and A precedes C still leaves B versus C open."""
    before = {v["appearance_id"]: set() for v in views.values() if v["status"] == "matched"}
    for order in orders:
        if order["current"] and order["kind"] == "reconciled" and order["status"] == "supported":
            before[order["after"]].add(order["before"])
    while before:
        ready = [look for look, pending in before.items() if not pending]
        if len(ready) != 1:
            return False
        del before[ready[0]]
        for pending in before.values():
            pending.discard(ready[0])
    return True


def sources(db, event):
    # Phase 2 describes physical coverage. Eligibility for automated use is a
    # distinct check, including permission for each ancestor of a derivative.
    coverage = evidence.coverage(db, event)
    versions = dict(db.execute("SELECT source_id,version FROM evidence_sources WHERE event_id=?", (event,)))
    tasks, views, pending = [], {}, defaultdict(list)
    for row in evidence.records(db, event):
        view = select(row, "view_id slot_id position source_id capture_id subject_id kind angle "
                      "status decision proposed_appearance match_revision appearance_id state_id "
                      "role usable limitation availability start_ms end_ms timed_ms edit ordinal "
                      "parent_id credit source_credit independence_group house_relation")
        view["source_version"] = versions[view["source_id"]]
        views[row["view_id"]] = view
        view.update(mode="withheld", rights={})
        if view["status"] != "matched":
            pending[row["capture_id"], row["subject_id"]].append(view)
            view["blocked"] = view["status"]
            continue
        try:
            binding = view_binding(db, event, view["appearance_id"], view["state_id"],
                                   view["view_id"], view["match_revision"])
            view.update(mode=binding["mode"], rights=binding["rights"])
            if binding["mode"] == "withheld":
                view["blocked"] = view["limitation"] or "Usability or source availability"
        except (PermissionError, ValueError) as exc:
            view["blocked"] = str(exc)
    for track, items in pending.items():
        tasks.append(task(event, "match", track, "withheld",
                          "Reconcile the subject track against distinctive context or retain the gap.",
                          attempted=any(v["match_revision"] for v in items),
                          views=[v["view_id"] for v in items],
                          positions=[select(v, "view_id source_id slot_id position status "
                                            "proposed_appearance match_revision") for v in items]))
    collection, sequence = coverage["collection"], coverage["sequence"]
    if collection["total_conflict"] or collection["missing"] != 0:
        tasks.append(task(event, "collection", (), "unknown_total" if
                          collection["verified_total"] is None else "count_gap",
                          "Check the event scope, independent total and missing appearances.",
                          counts=collection))
    # Retain order endpoints and revision pins without exporting locators.
    for report in [coverage, *coverage["by_source"].values()]:
        for order in report["sequence"]["orders"]:
            order.pop("locator", None)
    outdated = [o["order_id"] for o in sequence["orders"]
                if not o["current"] and o["status"] != "rejected"]
    unique = _unique_sequence(views, sequence["orders"])
    if sequence["gaps"] != 0 or outdated or sequence["disputed_pairs"] or not unique:
        tasks.append(task(event, "sequence", (), "incomplete",
                          "Check disputed or missing order links and document any remaining gaps.",
                          stale_orders=outdated, disputed_pairs=sequence["disputed_pairs"],
                          unique_supported_order=unique, orders=sequence["orders"],
                          gaps=sequence["gaps"]))
    for source, report in coverage["by_source"].items():
        missing = report["unrepresented_numbers"]
        if missing:
            tasks.append(task(event, "positions", source, "numbering_gap",
                              "Reconcile original publisher positions separately from appearances.",
                              source_id=source, unrepresented_numbers=missing))
    return coverage, views, tasks


def opportunities(db, event, views):
    """The latest assessment of each view can itself be stale. Never revive an older one."""
    checks = defaultdict(list)
    for check in rows(db, """SELECT a.* FROM evidence_assessments a WHERE event_id=?
            AND NOT EXISTS (SELECT 1 FROM evidence_assessments n
                WHERE n.event_id=a.event_id AND n.target_id=a.target_id
                  AND n.view_id=a.view_id AND n.revision>a.revision)
            ORDER BY target_id,view_id""", (event,)):
        view = views[check["view_id"]]
        check["current"] = (view["status"] == "matched" and
                            view["match_revision"] == check["match_revision"])
        checks[check["target_id"]].append(check)
    result = {}
    for target in rows(db, "SELECT * FROM evidence_targets WHERE event_id=? ORDER BY target_id", (event,)):
        key = target["target_id"]
        latest = checks[key]
        current = [c for c in latest if c["current"]]
        attempted = any(c["visibility"] != "unexamined" for c in current)
        adequate = any(c["adequate"] for c in current)
        if target["eligibility"] == "excluded":
            status, action = "excluded", None
        elif target["eligibility"] == "unknown":
            status, action = "eligibility_unknown", "Resolve eligibility or preserve alternative populations."
        elif adequate:
            status, action = "adequate", None
        elif not attempted:
            status = "stale" if latest and not current else "not_examined"
            action = "Assess the requirement on a current matched view via evidence.assess."
        else:
            status, action = "limited", "Seek the missing cue or record the unresolved limitation."
        target.pop("event_id")
        result[key] = task(event, "target", key, status, action, attempted=attempted,
                           adequate=adequate, assessments=latest, bindings=[], **target)
    return result
