"""Offline D35–D40 and D43 inspection for a migrated work connection.

report(db, event_id, appearance_id=None) returns JSON-ready operator data.
The queue lists outstanding task IDs in the tasks array. review_queue returns
the corresponding rows. Event views and D36 coverage always cover the whole
event. A region with a recorded sweep isn't proof of all feature checks.
Only supported Phase 3 human adjudications resolve scoped questions. An
unresolved adjudication can finish review without resolving classification.

review_discovery is the only write. For example, given a current proposal
row p and one operator-mapped visual question q from the 4A format::

    result = review_discovery(db, event, p["task_id"], input_digest=p["input_digest"],
        based_on=p["review_revision"], reviewer=reviewer, origin="human",
        reason=reason, decision="plan", author=author, question=q)
    plan = result["plan"]

No question is inferred from proposal text. Pass the plan separately to the
visual runner for drafts only. For exhausted evidence use decision="defer",
status="not_observable" (or "indeterminate"/"conflicting") and missing=...
instead of author and question. For an already recorded question use
decision="link" with its observation_revision. Use decision="reopen"
to undo routing.
The operator report must never be given to a blind reviewer. Use the
separate Phase 3/measurement packet workflow for controlled delivery.
"""

from .report import report, review_discovery, review_queue
