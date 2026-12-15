"""Versioned, operator-supplied discovery dispositions. Never create answers.

An inspection run contains just a reference to a proposal. Its Phase 1
review history holds the versioned routing instructions. Only explicit
review_discovery writes. An unrelated review of a visual run cannot close
a task. A review is a provenance assertion, not reviewer authentication.
"""

from .. import runs
from ..observations.definitions import EDITION
from ..observations.storage import dump, text, token
from ..visual.adapters import digest, parse
from ..visual.runner import _heads
from ..visual.scope import inspect
from .core import identity, question_key, select

VERSION = "inspection-routing-v1"
UNRESOLVED = ("indeterminate", "conflicting", "not_observable")


def _manifest(event, key):
    return dict(collection=event, scope="inspection/" + key, input_version=key,
                software_version=VERSION, method_version=EDITION, sources={"proposal": key},
                models={}, settings={}, steps=["identify"])


def _source(proposal, views):
    scope = select(proposal, "appearance_id state_id")
    # A repeated scan in a follow-up run should not itself cancel a routing
    # decision. Retain all its references, but compare distinct evidence.
    available = [v for v in views.values() if select(v, "appearance_id state_id") == scope]
    links = sorted({dump(select(r, "view_id match_revision status side visibility clue limitation"))
                    for r in proposal["readings"]})
    return digest([available, links])


def _link(item, questions, revision):
    """Require an exact current observation on a cited view, not term similarity."""
    token(revision)
    cited = {(r["view_id"], r["match_revision"]) for r in item["readings"] if r["status"] == "current"}
    for q in questions:
        if q["kind"] != "question" or q.get("basis") != "visual":
            continue
        if any(q[k] != item[k] for k in ("appearance_id", "state_id", "side")):
            continue
        if q["plans"] and not any(p["zone"] == item["zone"] for p in q["plans"]):
            continue
        for h in q["heads"]:
            if h["observation_revision"] != revision or not h["current"] or h["stage"] == "blind":
                continue
            if any((v["view_id"], v["match_revision"]) in cited for v in h["evidence"]):
                return q["task_id"]
    raise ValueError("Link a current non-blind observation with the same scope and evidence")


def _apply(item, review, questions, rules):
    # Generic run reviews can contain arbitrary notes. A malformed or
    # unrelated note must leave the work outstanding.
    note = parse(review["note"])
    text(note["reason"], note["input_digest"])
    if (review["decision"] != "reviewed" or note["origin"] != "human" or
            note["evidence_digest"] != item["evidence_digest"]):
        raise ValueError("Stale or unsupported routing decision")
    item["review"] = select(note, "decision reason origin")
    if note["decision"] == "reopen":
        return
    if not item["steps"]:
        raise ValueError("No current discovery evidence")
    if note["decision"] == "defer" and note["status"] in UNRESOLVED:
        text(note["missing"])
        item.update(status="deferred", complete=True, next_action=None,
                    unresolved=note["status"], missing=note["missing"])
    elif note["decision"] == "link":
        qid = _link(item, questions.values(), note["observation_revision"])
        item.update(status="mapped", complete=True, next_action=None, question_id=qid,
                    observation_revision=note["observation_revision"])
    elif note["decision"] == "plan":
        plan = note["plan"]
        q, = plan["questions"]
        token(q["rule_revision"])
        if (rules.get(q["feature_id"]) != q["rule_revision"] or
                q["zone"] != item["zone"] or q["side"] != item["side"]):
            raise ValueError("Stale plan or question")
        qid = note["question_id"]
        item["question_id"] = qid
        question = questions.get(qid)
        if question and any(p["plan_digest"] == digest(plan) for p in question["plans"]):
            item.update(status="mapped", complete=True, next_action=None)
        else:
            item.update(status="follow_up", next_action="Run the reviewed scoped plan with current pins.")
    else:
        raise ValueError("Unexpected routing decision")


def apply_reviews(event, tasks, views, rules, reviews):
    questions = {t["task_id"]: t for t in tasks if t["kind"] == "question"}
    for item in tasks:
        if item["kind"] != "proposal":
            continue
        key = item["task_id"]
        state = reviews.get(key)
        item["evidence_digest"] = _source(item, views)
        item["review_revision"] = 0
        if not state or not state["reviews"]:
            continue
        review = state["reviews"][-1]
        item.update(review_run_id=state["run_id"], review_revision=review["revision"])
        if state["manifest"] != _manifest(event, key):
            raise ValueError("Unexpected inspection manifest")
        try:
            _apply(item, review, questions, rules)
        except (TypeError, KeyError, ValueError, OverflowError):
            item.update(status="stale", next_action="Recheck discovery evidence and revise the routing decision.")


def route(db, event_id, item, tasks, *, observation_revision, reviewer, origin, reason, decision, status, missing,
          question, author, views):
    task_id, input_digest, based_on = item["task_id"], item["input_digest"], item["review_revision"]
    if origin != "human" or decision not in ("plan", "link", "defer", "reopen"):
        raise ValueError("Specify an explicit human routing decision")
    note = dict(decision=decision, origin=origin, reason=reason, input_digest=input_digest,
                evidence_digest=item["evidence_digest"])
    if decision != "reopen" and not item["steps"]:
        raise ValueError("No currently supported discovery evidence")
    if decision != "plan" and any(k is not None for k in (question, author, views)):
        raise ValueError("Only a plan takes a question, author or views")
    if decision != "link" and observation_revision is not None:
        raise ValueError("Only a link takes an observation revision")
    if decision == "defer":
        if status not in UNRESOLVED:
            raise ValueError("Defer only with an explicit unresolved state")
        text(missing)
        note.update(status=status, missing=missing)
    elif status is not None or missing is not None:
        raise ValueError("Supply a status and missing cue only for deferral")
    elif decision == "link":
        note.update(observation_revision=observation_revision,
                    question_id=_link(item, tasks, observation_revision))
    elif decision == "plan":
        text(author)
        cited = {(r["view_id"], r["match_revision"]) for r in item["readings"] if r["status"] == "current"}
        if views is None:
            views = [dict(view_id=v, match_revision=n) for v, n in sorted(cited)]
        plan = dict(event_id=event_id, author=author, questions=[question], views=views,
                    **select(item, "appearance_id state_id"))
        inspected = inspect(db, plan)
        if inspected["skipped"]:
            raise ValueError("Use one question and only usable views")
        q = plan["questions"][0]
        if (q["zone"] != item["zone"] or q["side"] != item["side"] or q.get("basis", "visual") != "visual"):
            raise ValueError("Keep the same visual zone and wearer side")
        if not any((v["view_id"], v["match_revision"]) in cited for v in plan["views"]):
            raise ValueError("Include a current view of the discovery")
        _heads(db, plan, inspected)
        key = question_key(dict(q, **select(item, "appearance_id state_id")))
        note.update(question_id=identity(event_id, "question", key), rule_revision=q["rule_revision"],
                    plan=plan)
    run_id = runs.start(db, _manifest(event_id, task_id))
    runs.checkpoint(db, run_id, "identify", dict(task_id=task_id))
    runs.review(db, run_id, "reviewed", reviewer, dump(note), based_on)
    return dict(run_id=run_id, review_revision=based_on + 1, task_id=task_id, **note)
