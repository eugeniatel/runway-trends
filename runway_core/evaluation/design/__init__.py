"""D42 operator-only rehearsal. Allocate whole looks on a migrated work database.

    from runway_core.evaluation import design

    ledger = {k: {"exposure": "unseen", "captures": {"c-" + k: "unseen"},
                  "basis": "Synthetic ledger"} for k in ("a", "b")}
    protocol = {"selection": "representative", "blind": 2, "calibration": 0}
    plan = design.allocate(db, "E", protocol, ledger, "trial-1")
    options = {k: plan[k] for k in ("assignments", "selection",
                                    "unseen_designs", "whole_sequences")}
    # Pass **options to measurement.freeze_split with its task-specific arguments.

Counts are groups. Choose the seed independently before inspecting results.
Request at least one group across the two draws. A calibration-only plan
provides no blind sample.
Representative draws rank eligible groups by SHA-256 of the canonical JSON
array [algorithm, event ID, seed, sorted appearance IDs], taking blind first
and calibration next, without replacement. For targeted work, use e.g.
{"selection":"targeted","targets":["a"],"blind":1,"calibration":0}.
Targets expand to entire groups. Calibration uses the remaining ranked groups.

Supply a basis for every registered look, accounting for prior use across
features, exercises, chapters, drafts and other events. Each matched capture
needs exposure including all its derivatives. Labels are unseen, exposed or
unknown. Optional protocol.features lists required keys in each look's
features exposure map. Optional protocol.roster takes a typed visual roster
pin. With either scope, drafts for other features count as prior use.
Without a roster pin the task checks remain with freeze_split.

Use protocol.unseen_designs=true with family_id and family_exposure for
every look (including singletons). Supply overlapping memberships in a
families map of family ID to exposure. All declared links constrain sampling
even for familiar designs. Phase 5 takes one original family per look (the
first sorted ID if only a map was given). Retain the full operator frame
and carry all overlaps forward. For sequence claims pass a complete
protocol.whole_sequences mapping of sequence ID to ordered appearance IDs.
Membership and completeness are declarations, never inferred from filenames.
"""

from ...collection import _check_database
from ...measurement import review
from ...observations.storage import atomic, text
from ...synthesis.replay import digest, distinct_ids, snapshot
from ...visual.adapters import fields
from ._frame import declarations, groups, read_frame

__all__ = ["allocate"]

_ALGORITHM = "D42-group-sha256-v1"


def _protocol(protocol):
    fields(protocol, {"selection", "blind", "calibration"},
           {"targets", "features", "roster", "unseen_designs", "whole_sequences"})
    blind, calibration = protocol["blind"], protocol["calibration"]
    if any(type(n) is not int or n < 0 for n in (blind, calibration)) or blind + calibration == 0:
        raise ValueError("Expected nonnegative counts with at least one requested group")
    distinct_ids(protocol.get("features", []))
    if protocol["selection"] == "targeted":
        if not distinct_ids(protocol.get("targets")):
            raise ValueError("Name at least one targeted appearance")
    elif protocol["selection"] != "representative" or "targets" in protocol:
        raise ValueError("Separate representative selection from targeted challenges")


def _draw(event_id, protocol, seed, components, ledger):
    blind, calibration = protocol["blind"], protocol["calibration"]
    eligible = [g for g in components if not g["reasons"]]
    total = len(eligible)
    if blind + calibration > total:
        raise ValueError(f"Requested {blind + calibration} groups but only {total} eligible groups remain")
    ranked = sorted(eligible, key=lambda g: digest([_ALGORITHM, event_id, seed, g["appearances"]]))
    targeted = protocol["selection"] == "targeted"
    if targeted:
        owner = {look: g["group_id"] for g in eligible for look in g["appearances"]}
        if not set(protocol["targets"]) <= owner.keys():
            raise ValueError("A target is unknown or belongs to an excluded group")
        selected = {owner[k] for k in protocol["targets"]}
        if len(selected) != blind:
            raise ValueError("Blind count must equal the number of distinct targeted groups")
        ranked = [g for g in ranked if g["group_id"] not in selected]
    else:
        selected = {g["group_id"] for g in ranked[:blind]}
        ranked = ranked[blind:]
    calibration_ids = {g["group_id"] for g in ranked[:calibration]}
    excluded, probabilities = {}, {}
    for group in components:
        key = group["group_id"]
        split = "blind" if key in selected else "calibration" if key in calibration_ids else "development"
        group["split"] = split
        for look in group["appearances"]:
            ledger[look]["split"] = split
            if group["reasons"]:
                excluded[look] = group["reasons"]
            probabilities[look] = None if targeted else (0.0 if group["reasons"] else blind / total)
    inference = ("Eligible registered groups in this event only. Appearances within a group "
                 "share one draw. Account for group size when estimating look totals.")
    if targeted:
        inference = "Named challenge groups only. No representative estimates."
    elif not blind:
        inference = "Calibration only. No blind sample or representative estimates."
    return dict(groups=components, excluded=excluded, inclusion_probabilities=probabilities,
                registered_appearances=len(ledger), eligible_appearances=len(ledger) - len(excluded),
                eligible_groups=total, sampling_unit="connected group of whole appearances",
                inference=inference)


@atomic
def allocate(db, event_id, protocol, exposure, seed):
    """Return a detached JSON plan in one read snapshot. No split or packet is written.

    frame_hash covers the pre-draw evidence and eligibility declarations,
    independent of counts and seed. excluded records forced development only.
    Probabilities are marginal for blind inclusion before either partition
    is drawn, zero for excluded looks and null for targeted protocols.
    """
    text(event_id, seed)
    protocol, exposure = snapshot([protocol, exposure])
    _protocol(protocol)
    _check_database(db)
    frame = read_frame(db, event_id, protocol, exposure)
    ledger = declarations(frame)
    draw = _draw(event_id, protocol, seed, list(groups(frame, ledger)), ledger)

    # Repeat the exact Phase 5 checks for the finished draw. Never silently
    # redraw failures or relax the downstream freeze's independent safeguards.
    unfamiliar, sequences = frame["unseen_designs"], frame["whole_sequences"]
    assignments, _ = review._ledger(set(ledger), frame["views"], ledger, unfamiliar, sequences)
    review._prior(db, event_id, assignments, unfamiliar)
    review._references_open(db, event_id, {k: v for k, v in assignments.items()
                                           if v["split"] != "development"})
    return dict(event_id=event_id, status="rehearsal", protocol=protocol, seed=seed,
                algorithm=_ALGORITHM, frame_hash=digest(frame), frame=frame, assignments=assignments,
                selection=protocol["selection"], unseen_designs=unfamiliar, whole_sequences=sequences,
                limitations=[
                    "Operator record only. No evidence delivery, rights check or reviewer verification.",
                    "Exposure and links outside this event rely on the supplied ledger. Current machine "
                    "drafts are possible prediction inputs. Declare any prior use, including tuning.",
                    "Group separation cannot establish independence, full coverage or a verified order.",
                    "Representative probabilities assume a single seed chosen independently in advance. "
                    "Keep targeted work separate. No inference to excluded looks or future collections.",
                ], **draw)
