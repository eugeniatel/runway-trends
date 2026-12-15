"""Read-only D129 union over two aligned, current measurement snapshots."""

from ..observations.storage import atomic
from .counts import _summary, _unresolved
from .storage import require


def _index(report):
    if report["withheld_reason"]:
        raise ValueError("Reconcile withheld units before combining pattern measures")
    members = {m["semantic_key"]: m for m in report["members"]}
    if len(members) != len(report["members"]):
        raise ValueError("Repeated pattern unit")
    return members


def _union(motif, structure):
    a, b = _index(motif), _index(structure)
    if a.keys() != b.keys():
        raise ValueError("Align the two pattern populations before taking the union")
    for key, left in a.items():
        right = b[key]
        if left["state_ids"] != right["state_ids"]:
            raise ValueError("Align pattern configurations before taking the union")
        statuses = {left["status"], right["status"]}
        if "not_applicable" in statuses and len(statuses) > 1:
            raise ValueError("Reconcile eligibility for both pattern questions in this scenario")
        if "present" in statuses:
            status = "present"
        elif statuses in ({"absent"}, {"not_applicable"}):
            status = left["status"]
        else:
            status = _unresolved(statuses)
        yield dict(unit_id=left["unit_id"], semantic_key=key, appearance_id=left["appearance_id"],
                   status=status, adequate=left["adequate"] and right["adequate"],
                   inspected=left["inspected"] and right["inspected"],
                   missing=left["missing"] and right["missing"],
                   slots=dict(motif=left["slots"], structural=right["slots"]),
                   revisions=left["revisions"] + right["revisions"])


@atomic
def pattern_prevalence(db, event_id, *, motif_revision, structural_revision):
    """Compare motif-only, structural and inclusive prevalence on one frame.

    Pass measurement revisions from measure(), never observation or roster
    revisions. Match by registered semantic unit, independent of target IDs.
    Use the same declared eligibility scenarios on both questions. One
    positive suffices for the union, but only two exclusions prove absence.
    """
    motif = require(db, event_id, motif_revision, "measurement")
    structure = require(db, event_id, structural_revision, "measurement")
    if (motif["feature_id"] != "surfaces_motif" or structure["feature_id"] != "surfaces_structural_pattern"
            or any(motif[k] != structure[k] for k in
                   ("scope", "level", "unit", "qualifier", "basis", "methodology", "value"))
            or motif["reports"].keys() != structure["reports"].keys()):
        raise ValueError("Expected matching motif and structural pattern questions and scenarios")
    reports = {}
    for name, left in motif["reports"].items():
        right = structure["reports"][name]
        members = list(_union(left, right))
        inclusive = _summary(members, motif["scope"], "motif_or_structural_pattern")
        inclusive.update(unit=motif["unit"], qualifier=motif["qualifier"])
        reports[name] = dict(motif=left["counts"], structural=right["counts"], inclusive=inclusive,
                             members=members, assignments=dict(motif=left["assignment"],
                                                              structural=right["assignment"]))
    return dict(event_id=event_id, motif_revision=motif_revision, structural_revision=structural_revision,
                scope=motif["scope"], unit=motif["unit"], level=motif["level"], reports=reports,
                uncertainty=motif["uncertainty"])
