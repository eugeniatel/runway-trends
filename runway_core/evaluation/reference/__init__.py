"""Operator-only D40/D42/D178 whole-look reconciliation on a migrated connection.

Use measurement.review_packet separately *after* freezing predictions. Record
visual blind observations and human adjudications with observations.record.
Use the same entity ID for the same reference item across readers and views.
Do not add discoveries to evidence_targets (that would change the freeze).
Supply JSON lists of predictions and reviewer inventories. For example, with
one held-out appearance, one issued token, and one independent-object task::

    from runway_core import dependencies as dep, visual
    from runway_core.evaluation import reference
    pin = dep.measurement("E", lock, kind="predictions")
    check = dict(status="complete", tokens=[issued], reason="Synthetic sweep")
    regions = {zone: dict(check) for zone in visual.ZONES}
    regions["torso_back"]["readings"] = [dep.observation("E", blind)]
    prior = dict(appearance="unseen", captures={"c-a": "unseen"},
                 features={"garments_independence": "unseen"}, drafts="unseen",
                 scores="unseen", publisher_hints="unseen", other_reviews="unseen",
                 basis="Synthetic declaration")
    inventory = [dict(appearance_id="a", reviewer="reader", exposure=prior,
                      whole=check, regions=regions)]
    links = dict(matcher="matcher", method="alignment-v1", basis="Synthetic boundary",
                 matches=[dict(prediction=pin, unit_id="coat", reason="Same outer edge",
                               reference=dep.observation("E", adjudication))])
    result = reference.reconcile(db, "E", [pin], inventory, links)

One inventory per reader and look. Declare prior exposure across development
sources and related views. Use unseen, exposed or unknown for each field,
including family if assigned. Name every matched capture and every evaluated
or discovered feature. Give the unrestricted whole pass separately from all
visual.ZONES. Each check has a reason, issued tokens and status complete,
partial, not_examined, not_observable, indeterminate or conflicting. List each
blind reading pin under its zone(s). A blank sweep is no negative. Use pending
(list of reasons on an inventory) for discoveries lacking observation records.

The independent matcher maps a frozen unit ID to one adjudication pin, or
null for unresolved. All present/absent calls need a link to support rates.
A missed or withheld proposal needs no link. The matcher may identify two
positive physical candidates with one independent object in the same look,
region, side and state. Only the first sorted unit receives credit. Attachment
requires the exact unordered participant pair, junction, side and state.
No similarity inference. Keep classification and specificity in Phase 5.
See tests/test_phase7b_reference.py for executable examples.
"""

from copy import deepcopy

from ...observations.storage import atomic
from .coverage import coverage
from .ledger import TASK, fields, freeze, reviews
from .matching import index_links, reconcile_task


@atomic
def reconcile(db, event_id, prediction_pins, inventory, links):
    """Read a consistent rehearsal snapshot. Never issue tokens or persist results.

    Invalid identifiers, roles, pin types, stale locks and incompatible links
    raise ValueError. Missing evidence and unresolved reviews remain gaps.
    Per-task counts are provisional where issues exist. Rates are then null.
    """
    tasks, plan = freeze(db, event_id, prediction_pins)
    matches = index_links(event_id, links, tasks)
    first = next(iter(tasks.values()))["frozen"]
    packets, records, references = reviews(db, event_id, first, plan, links["matcher"])
    sweep = coverage(db, event_id, inventory, tasks, plan, packets, records)
    reports = [reconcile_task(tasks[k], references, matches[k], sweep, records) for k in sorted(tasks)]
    scopes = {fields(t["roster"], TASK) for t in tasks.values()}
    extra = [r for r in references if fields(r, TASK) not in scopes]
    # Leave actual opaque credentials and source locators out of this report.
    declared = deepcopy(inventory)
    for row in declared:
        for cell in [row.get("whole"), *row["regions"].values()]:
            if cell:
                cell.pop("tokens", None)
    return dict(event_id=event_id, status="rehearsal", operator_only=True,
                method="whole-look-reference-v1",
                declarations=dict(inventory=declared, links=deepcopy(links),
                                  selection=first["selection"], split_exposure={
                                      look: plan["assignments"][look] for look in first["appearances"]}),
                database=dict(prediction_pins=[tasks[k]["pin"] for k in sorted(tasks)],
                              joint_split_revisions=first["joint_split_revisions"],
                              partition=first["partition"], prior_revision=first["prior_revision"],
                              appearances=first["appearances"], permissions=first["evaluation_permissions"],
                              observations=list(records.values())),
                coverage=sweep, tasks=reports, outside_tasks=extra,
                limitations=[
                    "Synthetic operator rehearsal only. No approval, media delivery or independent evaluation.",
                    "The database checks pins, roles and permitted evidence. Reviewer identities, exposure, "
                    "search completeness, cue adequacy and object alignment remain declarations.",
                    "Each task uses its own reference scope. Only unqualified physical independence counts "
                    "separate items. Attachment counts junctions. Other direct binary questions retain their unit.",
                    "Rates describe presence in frozen drafts only, conditional on complete declared scope. "
                    "No automatic acceptance, inference or change to Phase 5 denominators.",
                ])
