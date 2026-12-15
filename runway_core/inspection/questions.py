"""Reconcile explicit roster bindings, scheduled questions and Phase 3 heads."""

from collections import defaultdict
import json

from .. import observations as obs
from ..observations.storage import rows
from .core import FIELDS, identity, question_key, select, task


def roster_tasks(db, event, targets, rules):
    """Only a current, explicit roster binding relates a target to a question.

    No mapping by label, 'unit' text, side alone or similarity of questions.
    A binding in one scope cannot fill a missing slot in a different roster.
    """
    tasks, expected = [], defaultdict(list)
    for (revision,) in db.execute("""SELECT revision FROM measurement_snapshots s
            WHERE event_id=? AND kind='roster' AND NOT EXISTS (
                SELECT 1 FROM measurement_snapshots n WHERE n.previous=s.revision)
            ORDER BY revision""", (event,)):
        from .. import measurement
        snapshot = measurement.detail(db, event, revision)
        if not snapshot["current"]:
            tasks.append(task(event, "roster", snapshot["name"], "stale",
                              "Reconcile the population, rule and bindings before reusing this roster.",
                              measurement_revision=revision, invalid=snapshot["invalid"]))
            continue
        roster = snapshot["payload"]
        for slot in roster["slots"]:
            binding = dict(measurement_revision=revision, slot_id=slot["slot_id"],
                           target_id=slot["target_id"], entity_id=slot["entity_id"],
                           state_id=slot["state_id"], eligibility=slot["eligibility"],
                           level=roster["level"], unit=roster["unit"], value=roster.get("value"),
                           basis=roster["basis"], qualifier=roster["qualifier"],
                           family_id=roster["family_id"], feature_id=roster["feature_id"])
            if slot["entity_id"] and slot["eligibility"] != "excluded":
                key = question_key(dict(slot, **select(binding, "feature_id family_id basis qualifier")))
                binding["question_id"] = identity(event, "question", key)
                expected[key].append(binding)
            elif slot["eligibility"] != "excluded":
                tasks.append(task(event, "mapping", [snapshot["name"], slot["slot_id"]], "unmapped",
                                  "Map this opportunity to its entity and state in a revised roster.",
                                  **select(slot, "appearance_id side region"), **binding))
            if slot["target_id"] is not None:
                targets[slot["target_id"]]["bindings"].append(binding)
    for target in targets.values():
        feature = target["feature"]
        if feature and not target["bindings"] and target["eligibility"] != "excluded":
            known = feature in rules
            tasks.append(task(event, "mapping", target["target_id"], "unmapped" if known else "provisional",
                              "Bind the exact entity and state via measurement.freeze_roster." if known else
                              "Keep the provisional term. Compare related cases before defining a question.",
                              feature=feature, **select(target, "appearance_id target_id region side")))
    return tasks, expected


def _heads(db, event):
    from ..visual.evidence import temporal_changes

    evidence, inputs, invalid = defaultdict(list), defaultdict(list), defaultdict(list)
    for link in rows(db, """SELECT e.revision_id,e.view_id,e.match_revision,e.capture_id,e.role,
                e.visibility,e.side,e.limitation,e.clue FROM obs_evidence e
            JOIN obs_readings r USING(event_id,revision_id) WHERE e.event_id=? AND r.stage<>'blind'
            ORDER BY e.revision_id,e.view_id,e.side,e.clue""", (event,)):
        evidence[link.pop("revision_id")].append(link)
    for revision, source, role in db.execute("""SELECT revision_id,input_id,role FROM obs_dependencies
            WHERE event_id=? AND role IN ('review','attribution') ORDER BY revision_id,role,position""", (event,)):
        inputs[revision, role].append(source)
    for revision, cause, source in db.execute("""SELECT i.revision_id,i.cause,i.cause_id
            FROM obs_invalid i JOIN obs_readings r USING(revision_id)
            WHERE r.event_id=? ORDER BY i.revision_id,i.cause_id,i.cause""", (event,)):
        invalid[revision].append(dict(cause=cause, cause_id=source))
    for revision, issues in temporal_changes(db, event).items():
        invalid[revision].extend(issues)
    heads = defaultdict(list)
    first = {}
    for item in rows(db, """SELECT r.*,h.origin,h.run_id,h.reason,h.stream,
            NOT EXISTS(SELECT 1 FROM obs_revisions n WHERE n.previous=h.revision_id) AS latest
            FROM obs_revisions h JOIN obs_readings r USING(event_id,revision_id)
            WHERE h.event_id=? ORDER BY h.revision_id""", (event,)):
        key, stage, rev = question_key(item), item["stage"], item["revision_id"]
        first.setdefault(item["stream"], rev)
        if stage == "draft":
            first.setdefault(key, rev)
        if not item["latest"]:
            continue
        head = dict(observation_revision=rev, current=not invalid[rev], invalid=invalid[rev],
                    review_inputs=inputs[rev, "review"], claim_revisions=inputs[rev, "attribution"],
                    **select(item, "stage origin run_id rule_revision"))
        # Operator routing only. No tokens, author, clues, answers or evidence
        # from the blind stream. Never pass these rows into an adapter.
        if stage != "blind":
            head.update(**select(item, "status value reason missing uncertainty negative_coverage"),
                        alternatives=json.loads(item["alternatives"]), evidence=evidence[rev],
                        unproposed=bool(item["unproposed"]))
        elif first.get(key, rev+1) > first[item["stream"]]:
            head["unproposed"] = True
        heads[key].append(head)
    return heads


def _disposition(heads, schedule, visual_access):
    current = [h for h in heads if h["current"]]
    decision = next((h for h in current if h["stage"] == "adjudication"), None)
    reviews = [h for h in current if h["stage"] in ("blind", "assisted")]
    draft = next((h for h in current if h["stage"] == "draft"), None)
    if decision:
        pinned = set(decision["review_inputs"])
        if decision["origin"] != "human" or not pinned or any(
                h["origin"] != "human" for h in reviews if h["observation_revision"] in pinned):
            return "unsupported_origin", "Check review provenance before relying on the decision."
        if {h["observation_revision"] for h in reviews} != pinned:
            return "outstanding_review", "Reconcile the outstanding reviews with the decision."
        if decision["status"] in ("present", "absent"):
            return "resolved", None
        if decision["status"] == "not_applicable":
            return "excluded", None
        if decision["status"] != "not_examined":
            return "unresolved", None
        return "not_examined", "Finish inspection before adjudicating this question."
    if any(h["stage"] == "adjudication" for h in heads):
        return "stale", "Recheck invalid inputs, then revise the adjudication with current pins."
    if reviews:
        return "needs_adjudication", "Adjudicate the scoped reviews separately from the drafts."
    if any(not h["current"] for h in heads) or (not draft and any(q["stale_rule"] for q in schedule)):
        return "stale", "Replace stale inputs and repeat the affected inspection or review."
    if draft and draft["status"] != "not_examined":
        if draft["status"] in ("indeterminate", "conflicting", "not_observable"):
            return "withheld", "Seek the missing cue or review and retain explicit uncertainty."
        return "needs_review", "Review the exact draft revision. Check exclusions and negative coverage."
    if not visual_access:
        return "blocked", "Restore permitted evidence or document what remains unobservable."
    if draft:
        return "not_examined", "Complete the skipped inspection and revise the pinned draft."
    if schedule:
        return "pending", "Finish the planned question and its verification or replan with current pins."
    return "unscheduled", "Plan this question or record a scoped assisted discovery as unproposed."


def question_tasks(db, event, schedule, expected, rules, views):
    heads = _heads(db, event)
    usable = {(v["appearance_id"], v["state_id"]) for v in views.values() if v["mode"] != "withheld"}
    entities = {e["entity_id"]: e for e in rows(db, """SELECT entity_id,kind,subject_id,parent_id
        FROM obs_entities WHERE event_id=?""", (event,))}
    participants = defaultdict(list)
    for rel, item in db.execute("""SELECT relationship_id,entity_id FROM obs_participants
            WHERE event_id=? ORDER BY relationship_id,position""", (event,)):
        participants[rel].append(item)
    for key in set(heads) | set(expected) | set(schedule):
        q = dict(zip(FIELDS, key))
        plans, readings, bindings = schedule[key], heads[key], expected[key]
        status, action = _disposition(readings, plans, q["basis"] == "claim" or
                                      (q["appearance_id"], q["state_id"]) in usable)
        decision = next((h for h in readings if h["current"] and h["stage"] == "adjudication"), None)
        supported = status in ("resolved", "unresolved", "excluded")
        resolved = status == "resolved"
        omissions = sorted({h["stage"] for h in readings if h.get("unproposed")})
        attempted = bool(any(h.get("status") != "not_examined" for h in readings)
                         or any(p["checkpoint"] for p in plans))
        private = not plans and not bindings and all(h["stage"] == "blind" for h in readings)
        if private:
            detail = dict(appearance_id=q["appearance_id"], blind_only=True)
        else:
            entity_id = q["entity_id"]
            definition = obs.rule(db, q["feature_id"])["definition"]
            detail = dict(**q, entity=entities[entity_id], participants=participants[entity_id],
                          rule_revision=rules[q["feature_id"]], decisions=definition["decisions"],
                          required_evidence=definition["required_evidence"], fallback=definition["fallback"])
        # A changed contextual view reopens the model work. An adjudication
        # with intact support remains a separate, current decision.
        draft = next((h for h in readings if h["current"] and h["stage"] == "draft"), None)
        context = [p for p in plans if draft and p["observation_revision"] == draft["observation_revision"]
                   and p["input_changes"]["context"]]
        if context:
            action = "Reinspect changed model inputs separately from cited evidence."
            status = "context_changed"
        yield task(event, "question", key, status, action, **detail,
                   scheduled=bool(plans), outside_plan=bool(readings and not plans),
                   plans=plans, heads=readings, bindings=bindings, omissions=omissions,
                   attempted=attempted, supported=supported, classification_resolved=resolved,
                   adjudicated_status=decision["status"] if supported else None)
