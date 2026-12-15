"""Read actual visual checkpoints, including partial runs. Never dispatch a model."""

from collections import defaultdict
import json

from .. import runs, visual
from ..visual.answers import readings, VISIBLE
from ..visual.runner import _input_changes, _plan
from .core import question_key, select, task


def _bindings(plan, pins, views):
    bindings = {}
    for i, pin in enumerate(plan["views"], 1):
        alias = "v" + str(i)
        view = views[pin["view_id"]]
        if (view["appearance_id"] != plan["appearance_id"] or
                view["state_id"] != plan.get("state_id") or
                view["match_revision"] != pin["match_revision"]):
            status = "stale_match"
        elif alias not in pins["views"] or view["mode"] == "withheld":
            status = "withheld"
        elif view["rights"] != pins["rights"][alias]:
            status = "changed_permission"
        else:
            status = "current"
        bindings[alias] = dict(view_id=pin["view_id"], match_revision=pin["match_revision"],
                               status=status)
    return bindings


def _scheduled(db, plan, state, scope, questions, rules):
    steps = state["completed"]
    final = steps.get("verification", {})
    changes = _input_changes(db, state, plan, final)
    for item in plan["questions"]:
        key = item["key"]
        q = question_key(dict(item, **scope))
        stage = next((s for s, step in steps.items() if key in step.get("questions", {})), None)
        raw = steps[stage]["questions"][key]["proposal"] if stage else None
        check = final.get("checks", {}).get(key)
        questions[q].append(dict(
            run_id=state["run_id"], key=key, zone=item["zone"], domain=item["domain"],
            plan_digest=state["manifest"]["input_version"],
            rule_revision=item["rule_revision"], stale_rule=rules.get(item["feature_id"]) != item["rule_revision"],
            checkpoint=stage, candidate_status=raw["answer"]["status"] if raw else None,
            observation_revision=final.get("drafts", {}).get(key), input_changes=changes.get(key),
            verification=check["verdict"] if check else None, route=final.get("routes", {}).get(key)))


def scan_runs(db, event, views, rules):
    """Use the ledger's reader inside the outer report snapshot.

    runs.status opens a new transaction and cannot be nested. _status retains
    the same manifest integrity check. _plan checks the exact 4A protocol.
    """
    history, scans, questions, reviews = [], defaultdict(list), defaultdict(list), {}
    for run_id, raw in db.execute("SELECT run_id,manifest FROM analysis_runs ORDER BY run_id"):
        manifest = json.loads(raw)
        if manifest["collection"] != event:
            continue
        if manifest["scope"].startswith("inspection/"):
            reviews[manifest["scope"][len("inspection/"):]] = runs._status(db, run_id)
        if not manifest["scope"].startswith("visual/"):
            continue
        state = runs._status(db, run_id)
        plan = _plan(state["manifest"])
        scope = dict(appearance_id=plan["appearance_id"], state_id=plan.get("state_id"))
        pins = manifest["settings"]["pins"]
        bindings = _bindings(plan, pins, views)
        steps = state["completed"]
        summary = dict(**scope, **select(state, "run_id status next_step review_status"),
                       completed=list(steps), views=bindings, questions=len(plan["questions"]),
                       visual_questions=sum(not q.get("claims") for q in plan["questions"]),
                       omitted=[v["view_id"] for v in pins["omitted"]],
                       failed=list(state["failed"]), review_revision=len(state["reviews"]),
                       passes={}, motion=steps.get("motion", {}).get("inspection"))
        history.append(summary)
        _scheduled(db, plan, state, scope, questions, rules)
        for step, result in steps.items():
            records = readings({"readings": result.get("readings", [])}, pins["views"])
            summary["passes"][step] = dict(readings=len(records), calls=len(result["calls"]))
            for index, item in enumerate(records):
                link = bindings[item["view"]]
                scans[scope["appearance_id"], scope["state_id"]].append(dict(
                    run_id=run_id, step=step, index=index, **link, **select(item, "zone side visibility"),
                    clue=item["clue"], limitation=item.get("limitation"), proposals=item.get("proposals", [])))
    return history, scans, questions, reviews


def scope_tasks(event, appearance, state, views, history, records):
    """Collapse duplicate views into one task per responsibility, state and zone."""
    scope = dict(appearance_id=appearance, state_id=state)
    key = appearance, state
    linked = [v for v in views.values() if (v["appearance_id"], v["state_id"]) == key]
    usable = [v["view_id"] for v in linked if v["mode"] != "withheld"]
    included = {v["view_id"] for r in history if r["passes"] for v in r["views"].values()
                if v["status"] == "current"}
    omitted = sorted(set(usable) - included)
    blocked = [v["view_id"] for v in linked if v["mode"] == "withheld"]
    current = [r for r in records if r["status"] == "current"]
    result = []
    if not linked:
        status, action = "unmatched", "Check the subject match before planning inspection."
    elif not usable:
        status, action = "withheld", "Check view limitations, lineage and permissions before inspection."
    elif omitted:
        status, action = "omitted", "Assess omitted views for the missing evidence."
    else:
        status, action = ("limited" if blocked else "included"), None
    result.append(task(event, "views", key, status, action, **scope, attempted=bool(included),
                       included=sorted(included), omitted=omitted, withheld=blocked,
                       limitations={v["view_id"]: v["blocked"] for v in linked if "blocked" in v}))
    if not any(r["visual_questions"] for r in history):
        result.append(task(event, "features", key, "no_visual_questions",
                           "Reconcile the target roster and discoveries before planning scoped visual checks.",
                           **scope, run_ids=[r["run_id"] for r in history]))
    for step in ("inventory", "boundaries", "relationships", "motion", "composition", "verification"):
        # A successful transport call with [] is an attempt, not a positive
        # record that the whole look or even one specific region was checked.
        if step == "motion" and not any(
                v["kind"] in ("clip", "frame") and v["role"] != "replay" for v in linked):
            continue
        attempts = [r["run_id"] for r in history if r["passes"].get(step, {}).get("calls")]
        evidence = [r for r in current if r["step"] == step]
        status = "recorded" if evidence else "not_examined" if usable else "blocked"
        action = None if evidence else (visual.prompts.PROMPTS[step] if usable else
                                        "Check for a usable, permitted match before inspection.")
        result.append(task(event, step, key, status, action, attempted=bool(attempts),
                           **scope, run_ids=attempts, readings=evidence))
    gaps = []
    for zone, guide in visual.ZONES.items():
        sweep = [r for r in records if r["step"] == "sweep" and r["zone"] == zone]
        seen = [r for r in sweep if r["status"] == "current"]
        visible = any(r["visibility"] in VISIBLE for r in seen)
        if not seen:
            gaps.append(zone)
        status = "examined" if visible else "limited" if seen else "not_examined"
        action = (None if visible else "Check for permitted coverage of this region." if not usable
                  else "Seek a view that addresses the recorded limitation."
                  if seen else "Inspect independently. " + guide)
        result.append(task(event, "zone", (*key, zone), status, action, **scope, zone=zone,
                           attempted=bool(sweep), readings=sweep,
                           blocked=not usable, unexamined_views=sorted(set(usable) -
                                                                      {r["view_id"] for r in seen})))
    pending = [r["run_id"] for r in history if r["status"] != "completed"
               or r["review_status"] == "changes_requested"]
    if pending:
        result.append(task(event, "run", key, "incomplete",
                           "Check pending passes, retry failures or replace obsolete plans.",
                           **scope, run_ids=pending, attempted=True))
    summary = dict(**scope, run_ids=[r["run_id"] for r in history], usable_views=usable,
                   matched_views=[v["view_id"] for v in linked], omitted=omitted, withheld=blocked,
                   unexamined_regions=gaps, examined_regions=len(visual.ZONES)-len(gaps))
    return summary, result


def discoveries(event, scans):
    # Exact terms only. Matching text is useful for routing work, never for
    # inferring object counts, vocabulary, or an entity/feature relationship.
    groups = defaultdict(list)
    for scope, records in scans.items():
        for item in records:
            for term in dict.fromkeys(item["proposals"]):
                groups[(*scope, item["zone"], item["side"], term)].append(item)
    for key, records in groups.items():
        appearance, state, zone, side, term = key
        active = {r["step"] for r in records if r["status"] == "current"}
        yield task(event, "proposal", key, "provisional" if active else "withheld",
                   "Reconcile the visible form and boundary. Map a scoped question or retain the gap."
                   if active else "Recheck match and permission pins before using this discovery.",
                   appearance_id=appearance, state_id=state, attempted=True, zone=zone, side=side,
                   term=term, inventory="inventory" in active, sweep="sweep" in active,
                   steps=sorted(active), readings=records)
