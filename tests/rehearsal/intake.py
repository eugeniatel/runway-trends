"""Offline D20 rehearsal. Pixels are placeholders. All cues and reviews are simulated."""

from contextlib import ExitStack
from hashlib import sha256
from pathlib import Path

from runway_core import evidence, observations


# The synthetic walk log identifies looks by context outside the toe question.
_LOOKS = {
    "a": ["pleated hem", "spiral ankle tie"],
    "b": ["double cuff", "star above ankle"],
    "c": ["fringed hem", "striped sock"],
    "d": ["scalloped hem", "ankle chain"],
    "e": ["vented cuff", "dotted sock"],
}
_QUESTIONS = {
    "open": ("toe_exposure", "Trace the front edge and check for an enclosing upper"),
    "split": ("toe_division", "Trace the boundaries between toe compartments"),
}


def _targets():
    return [dict(target_id=f"{name}-{look}-{side}", appearance_id=look, feature=feature,
                 region="toe", side=side, unit="footwear side", eligibility="eligible",
                 basis="Both sides of the synthetic footwear pair", requirement=requirement)
            for look in _LOOKS for name, (feature, requirement) in _QUESTIONS.items()
            for side in ("left", "right")]


def _originals(root, cleanup, show, locator, views):
    """One distinct RGB pixel per capture, with no information about the answers."""
    event = show["event_id"]
    captures, slots = [], []
    for position, (view, look) in enumerate(views.items(), 1):
        capture = f"{event}-{view}"
        path = root / f"{capture}.ppm"
        pixels = b"P6\n1 1\n255\n" + bytes((ord(show["house"]), show["year"] - 2000, position))
        with path.open("xb") as stream:
            cleanup.callback(path.unlink)
            stream.write(pixels)
        captures.append(dict(capture_id=capture, origin="Simulated studio", sequence_id=event,
                             basis="Synthetic walk", independence_group=event,
                             independence_basis="One source for all angles"))
        detail = view == "detail-b"
        subject = dict(view_id=view, subject_id="wearer-" + look, usable=True,
                       angle="three_quarter" if detail else "front", anchors=_LOOKS[look])
        slots.append(dict(slot_id="slot-" + view, source_id="studio", capture_id=capture,
                          locator=f"{locator}#{position}", position=position, ordinal=position,
                          local_path=str(path), sha256=sha256(pixels).hexdigest(), width=1, height=1,
                          kind="detail" if detail else "photo", views=[subject],
                          notes="Left foot and cuff" if detail else "Full walk"))
    return captures, slots


def _assess(db, event, target, view):
    key = target["target_id"]
    if event == "A-2025" and key == "split-e-left":
        evidence.assess(db, event, key, view, reviewer="simulated coverage",
                        visibility="partial", adequate=False, cue="Notch at the toe",
                        limitation="Compartment boundary unclear", alternative="Surface groove",
                        next_evidence="Close-up from above")
    else:
        cue = ("Front edge and upper in view" if target["feature"] == "toe_exposure"
               else "Full toe compartment area in view")
        evidence.assess(db, event, key, view, reviewer="simulated coverage",
                        visibility="clear", adequate=True, cue=cue)


def _match(db, event, locator, views, targets):
    proposals = evidence.proposals(db, event)
    pairs = {(m["view_id"], m["appearance_id"]) for m in proposals["matches"]}
    if proposals["duplicates"] or pairs != set(views.items()):
        raise ValueError("Expected one unambiguous simulated match per original capture")
    for view, look in views.items():
        basis = "Walk log matches " + " and ".join(_LOOKS[look])
        evidence.review(db, event, view, "matched", look, expected_revision=0,
                        reviewer="simulated alignment", basis=basis)
        for target in targets:
            if target["appearance_id"] == look and (view != "detail-b" or target["side"] == "left"):
                _assess(db, event, target, view)
    for look in _LOOKS:
        wearer = observations.add_entity(db, event, look, "wearer-" + look, "subject", "wearer")
        observations.add_entity(db, event, look, "shoe-" + look, "physical_item", "shoe",
                                subject_id=wearer)
    walk = list(_LOOKS)
    for before, after in zip(walk, walk[1:]):
        evidence.record_order(db, event, before + after, before_view="v-" + before,
                              after_view="v-" + after, source_id="studio", locator=locator,
                              kind="reconciled", reviewer="simulated alignment",
                              basis="Matched to successive crossings in the synthetic walk log")


def register(db, root: Path, house: str, year: int) -> str:
    """Register one new show on a migrated, idle connection and a disposable directory."""
    if house not in ("A", "B") or type(year) is not int or year not in (2023, 2024, 2025):
        raise ValueError("Expected a synthetic house and year in the rehearsal panel")
    if db.in_transaction:
        raise ValueError("Finish the pending transaction before registering a show")
    root = root.resolve(strict=True)
    event = f"{house}-{year}"
    locator = "urn:synthetic:studio:" + event
    views = {"v-" + look: look for look in _LOOKS}
    if event == "A-2025":
        views["detail-b"] = "b"
    show = dict(event_id=event, house=house, year=year, season="PF", line="RTW",
                positioning="women", scope="Synthetic walk", format="runway",
                expected=len(_LOOKS), verified_total=len(_LOOKS), total_basis="Synthetic cast list",
                sequence_gaps=0, gap_basis="Complete synthetic walk log")
    source = dict(source_id="studio", locator=locator, medium="photo", version="synthetic-v1",
                  credit="Simulated studio", provenance="Locally generated placeholders", resolution="1 x 1 PPM",
                  availability="available", access="Offline rehearsal only", numbering="one_based",
                  stated_count=len(views), limitations="Scripted cues only. No visual validation.")
    targets = _targets()
    with ExitStack() as cleanup:
        with db:
            # The domain APIs use savepoints. Keep the entire show in one transaction.
            db.execute("BEGIN IMMEDIATE")
            if db.execute("SELECT 1 FROM evidence_events WHERE event_id=?", (event,)).fetchone():
                raise ValueError("A rehearsal requires a new event")
            evidence.intake(db, dict(event=show, sources=[source]))
            for action in ("storage", "automated_analysis"):
                evidence.set_permission(db, event, "studio", action, "allowed", expected_revision=0,
                                        reviewer="simulated rights", basis="Generated for this rehearsal")
            evidence.require_use(db, event, "studio", "storage")
            captures, slots = _originals(root, cleanup, show, locator, views)
            appearances = [dict(appearance_id=look, walk_id="walk-" + look, anchors=cues,
                                basis="Synthetic walk log") for look, cues in _LOOKS.items()]
            evidence.intake(db, dict(event=show, captures=captures, slots=slots,
                                     appearances=appearances, targets=targets))
            _match(db, event, locator, views, targets)
        cleanup.pop_all()
    return event
