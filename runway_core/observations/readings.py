"""Independent assessment streams with pinned review and rule inputs."""

import json

from .entities import entity
from .registry import rule
from .storage import append, atomic, dependencies, dump, head, one, rows, text, token
from .support import check_blind, check_evidence, check_question, save_evidence

STAGES = ("draft", "assisted", "blind", "adjudication")
PER_REVIEWER = ("assisted", "blind")
STATUSES = ("present", "absent", "indeterminate", "not_observable",
            "not_examined", "not_applicable", "conflicting")


def _review(db, event_id, appearance_id, question, stage, author, inputs, unproposed):
    from ..visual.evidence import temporal_changes

    if stage not in STAGES or type(unproposed) is not bool:
        raise ValueError("Unknown review stage or invalid omission flag")
    if unproposed and stage != "assisted":
        raise ValueError("Only assisted discoveries carry an omission flag")
    if stage == "blind":
        check_blind(db, event_id, appearance_id, author)
    if stage in ("draft", "blind") and inputs:
        raise ValueError("Draft and blind readings cannot use other reviews")
    if stage == "assisted":
        proposed = head(db, event_id, "observation", dump([question, "draft", None]))
        if unproposed:
            if proposed is not None or inputs:
                raise ValueError("An existing proposal needs an exact draft pin")
        elif proposed is None or list(inputs) != [proposed]:
            raise ValueError("Pin the latest draft or explicitly flag an unproposed discovery")
    if stage == "adjudication" and not inputs:
        raise ValueError("Pin at least one independent or assisted review")
    for revision in inputs:
        token(revision)
        if temporal_changes(db, event_id, revision):
            raise ValueError("Stale temporal support for review input")
        pinned = one(db, """SELECT stream,stage,author FROM obs_current_readings
                     WHERE event_id=? AND revision_id=?""", (event_id, revision),
                     "Stale or unknown review input")
        allowed = ("draft",) if stage == "assisted" else PER_REVIEWER
        if (pinned["stage"] not in allowed or json.loads(pinned["stream"])[0] != question
                or pinned["author"] == author):
            raise ValueError("Expected another contributor's current reading of this question")
        if stage == "adjudication" and db.execute("""
                SELECT 1 FROM obs_dependencies d JOIN obs_revisions r ON r.revision_id=d.input_id
                WHERE d.revision_id=? AND d.role='review' AND r.author=?""",
                (revision, author)).fetchone():
            raise ValueError("An adjudicator cannot decide their own proposal")


@atomic
def record(db, event_id, entity_id, feature_id, status, *, rule_revision, author,
           method, reason, region, side="unspecified", state_id=None, family_id=None,
           qualifier="", basis="visual", stage="draft", origin="unspecified", run_id=None,
           evidence=(), claims=(), inputs=(), unproposed=False, previous=None,
           value=None, alternatives=(), missing=None, uncertainty=None, negative_coverage=None):
    """Append one D38 answer. Return the revision token.

    Use qualifier to distinguish propositions such as silk vs wool. value is a
    supported reading within one question. A changed answer or rule needs the
    previous token, even if the old answer has already become stale. inputs are
    exact review pins. claims cites source claim revisions on the claim path.
    """
    from ..values import validate_answer

    text(event_id, entity_id, feature_id, status, author, method, reason, region, side, basis, stage)
    token(rule_revision)
    if qualifier != "":
        text(qualifier)
    for field in (state_id, family_id, value, missing, uncertainty, negative_coverage):
        if field is not None:
            text(field)
    if any(not isinstance(seq, (tuple, list)) for seq in (alternatives, evidence, claims, inputs)):
        raise ValueError("Use lists for alternatives, evidence, claims and review inputs")
    text(*alternatives)
    if status not in STATUSES or (status != "present" and value is not None):
        raise ValueError("Use a D38 state and reserve a supported value for presence")
    if stage == "blind" and basis != "visual":
        raise ValueError("Blind readings are visual only")
    target = entity(db, event_id, entity_id)
    saved = rule(db, feature_id)
    definition = saved["definition"]
    if saved["rule_revision"] != rule_revision:
        raise ValueError("Stale or mismatched rule revision")
    check_question(db, event_id, target, feature_id, definition, region, side, basis)
    if feature_id == "component_material" and not qualifier:
        raise ValueError("Specify the material under examination in qualifier")
    validate_answer(feature_id, qualifier, status, value)
    appearance = target["appearance_id"]
    question = [entity_id, feature_id, region, side, state_id, family_id, qualifier, basis]
    stream = dump([question, stage, author if stage in PER_REVIEWER else None])
    _review(db, event_id, appearance, question, stage, author, inputs, unproposed)
    links = check_evidence(db, event_id, target, state_id, region, side, author if stage == "blind" else None,
                           basis, status, evidence, claims, negative_coverage, alternatives, missing,
                           feature_id=feature_id, qualifier=qualifier, value=value)
    revision = append(db, event_id, "observation", stream, entity_id, previous, author, origin,
                      method, saved["methodology"], reason, run_id)
    dependencies(db, event_id, revision, inputs, "review")
    dependencies(db, event_id, revision, claims, "attribution")
    db.execute("""INSERT INTO obs_readings
        (event_id,revision_id,appearance_id,entity_id,feature_id,rule_revision,
         region,side,state_id,family_id,qualifier,basis,stage,unproposed,status,value,
         alternatives,missing,uncertainty,negative_coverage,evidence_count)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
               (event_id, revision, appearance, entity_id, feature_id, rule_revision,
                region, side, state_id, family_id, qualifier, basis, stage, unproposed,
                status, value, dump(alternatives), missing, uncertainty, negative_coverage, len(links)))
    save_evidence(db, event_id, revision, links)
    return revision


@atomic
def current(db, event_id, *, stage="draft", reviewer=None, basis="visual", feature_id=None,
            appearance_id=None, entity_id=None, family_id=None):
    """Valid heads only, one stage and one basis at a time. Never auto-promote a draft."""
    text(event_id)
    if stage not in STAGES or (stage in PER_REVIEWER) != (reviewer is not None):
        raise ValueError("Specify a reviewer for assisted and blind readings only")
    if basis not in ("visual", "claim"):
        raise ValueError("Specify visual or claim evidence")
    filters = dict(event_id=event_id, stage=stage, basis=basis, author=reviewer,
                   feature_id=feature_id, appearance_id=appearance_id, entity_id=entity_id,
                   family_id=family_id)
    filters = {k: v for k, v in filters.items() if v is not None}
    text(*filters.values())
    where = " AND ".join(f"{k}=?" for k in filters)
    result = rows(db, f"SELECT * FROM obs_current_readings WHERE {where} ORDER BY revision_id",
                  tuple(filters.values()))
    if result and basis == "visual":
        from ..visual.evidence import temporal_changes

        invalid = temporal_changes(db, event_id)
        result = [r for r in result if r["revision_id"] not in invalid]
    for r in result:
        r["alternatives"] = json.loads(r["alternatives"])
        del r["stream"]
    return result
