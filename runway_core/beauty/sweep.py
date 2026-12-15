"""D40, D181 and D186. Inspect every requested opportunity on one pinned view.

This module only reads registered metadata and supplied cues. It never opens media.
Use a separate sweep for each angle and keep the capture and the canonical subject
distinct. Nothing in a sweep changes the evidence or observation database.
"""

from copy import deepcopy
from dataclasses import asdict, dataclass
from typing import Optional, Tuple

from .. import observations as obs
from ..observations.storage import one, text, token
from .assessment import assess
from .rules import TESTS

METHOD = "beauty-cues-v1"
SIDES = ("left", "right")
TEMPORAL_CUES = {"continuous_sequence", "matched_frames", "matched_turn"}
# Midline regions and wearer-paired regions. An inspection roster is a set of
# questions to check, not a finding that every part exists or is visible.
REGIONS = {
    "hair": ("hairline crown back nape lengths", "temple side"),
    "complexion": ("forehead nose chin neck", "temple cheek under_eye jaw ear"),
    "eye": ("", "eye"),
    "brow": ("", "brow"),
    "lashes": ("", "upper_lashes lower_lashes"),
    "lips": ("upper_lip lower_lip", "mouth_corner"),
    "facial_hair": ("upper_lip below_lip chin neck", "connector cheek jaw sideburn"),
    "body": ("neck chest torso back", "shoulder arm hand leg foot"),
    "nails": ("", "fingernail toenail"),
}
# Questions whose declared test targets only part of a broad domain.
LOCAL = {
    "hair_sweep": "hairline temple side", "hair_part": "hairline crown",
    "fringe": "hairline", "hair_below_shoulder": "lengths",
    "ponytail": "back nape", "bun": "back crown nape", "blush": "cheek temple",
    "facial_connection": "connector", "lip_darker": "upper_lip lower_lip",
}


@dataclass(frozen=True)
class Unit:
    """One question within a wearer and state. Digit 1 is thumb or hallux.

    For a pair supply ordered Phase 3 participant IDs. Use subregion to name
    the attribute or interface, for instance 'lightness' or 'collar point'.
    """
    feature_id: str
    region: str
    side: str
    digit: Optional[int] = None
    subregion: str = ""
    participants: Tuple[str, ...] = ()

    def __post_init__(self):
        text(self.feature_id, self.region, self.side)
        if self.subregion != "":
            text(self.subregion)
        if self.feature_id not in TESTS or self.side not in (*SIDES, "central"):
            raise ValueError("Expected a visual question and a single wearer side or center")
        area = TESTS[self.feature_id].area
        if area in REGIONS:
            central, paired = REGIONS[area]
            allowed = central.split()
            if self.side in SIDES:
                allowed += paired.split()
            if self.region not in allowed:
                raise ValueError("Region or wearer side outside this feature's scope")
            local = LOCAL.get(self.feature_id[len("beauty_"):])
            if local and self.region not in local.split():
                raise ValueError("Question requires a different region")
        if area == "nails":
            if type(self.digit) is not int or self.digit not in range(1, 6):
                raise ValueError("One specific digit per nail question")
        elif self.digit is not None:
            raise ValueError("Use a nail unit for a digit and name the digit entity in a pair")
        if not isinstance(self.participants, tuple):
            raise ValueError("Use an ordered tuple of participant IDs")
        text(*self.participants)
        if area == "pair":
            if len(self.participants) != 2 or len(set(self.participants)) != 2 or not self.subregion:
                raise ValueError("Name two distinct participants and their interface or attribute")
        elif self.participants:
            raise ValueError("Participants belong to a relationship")


def regional_roster():
    """Default anatomical checklist. Supply a scoped replacement for exclusions,
    known exceptions, additional fields, experimental effects or garment pairs.
    """
    units = []
    for feature, test in TESTS.items():
        if test.area not in REGIONS:
            continue
        local = LOCAL.get(feature[len("beauty_"):])
        for paired, names in enumerate(REGIONS[test.area]):
            for region in names.split():
                if local and region not in local.split():
                    continue
                for side in SIDES if paired else ("central",):
                    for digit in range(1, 6) if test.area == "nails" else (None,):
                        units.append(Unit(feature, region, side, digit))
    return units


def _view(db, event, appearance, subject, state, view, revision):
    text(event, appearance, subject, view)
    token(revision)
    if state is not None:
        text(state)
    return one(db, """SELECT m.*,o.entity_id AS subject_id,r.state_id,r.role,
        v.subject_id AS capture_subject,v.usable,v.angle,s.source_id,s.slot_id,
        s.position,s.start_ms,s.end_ms,s.edit,s.playback,s.timebase_verified,s.locator
        FROM evidence_current_matches m
        JOIN evidence_reviews r USING(event_id,view_id,match_revision)
        JOIN evidence_views v USING(event_id,view_id)
        JOIN evidence_slots s USING(event_id,slot_id,capture_id)
        JOIN obs_entities o ON o.event_id=m.event_id AND o.appearance_id=m.appearance_id
        WHERE m.event_id=? AND m.appearance_id=? AND o.kind='subject' AND o.entity_id=?
        AND r.state_id IS ? AND m.view_id=? AND m.match_revision=?""",
               (event, appearance, subject, state, view, revision),
               "Unmatched or stale view, appearance, wearer or state")


def sweep(db, event_id, appearance_id, subject_id, state_id, *, view_id, match_revision,
          inspections, roster=None, mirrored=None, image_sides=None):
    """Return a draft packet. inspections maps Unit to cues for this view.

    Omitted units stay in the supplied denominator as not_examined. Mirroring
    does not imply a wearer side. Use image_sides to preserve image coordinates.
    """
    view = _view(db, event_id, appearance_id, subject_id, state_id, view_id, match_revision)
    units = regional_roster() if roster is None else list(roster)
    if any(not isinstance(u, Unit) for u in units) or len(units) != len(set(units)):
        raise ValueError("Use a unique roster of Unit questions")
    if image_sides is None:
        image_sides = {}
    if not isinstance(inspections, dict) or not isinstance(image_sides, dict):
        raise ValueError("Key inspections and image sides by Unit")
    if set(inspections) - set(units) or set(image_sides) - set(inspections):
        raise ValueError("Inspection or image side outside declared scope")
    if (mirrored is not None and type(mirrored) is not bool) or any(
            side not in (*SIDES, "central") for side in image_sides.values()):
        raise ValueError("Invalid image orientation")
    rows, symmetric = [], set()
    for unit in units:
        if unit.feature_id in ("beauty_contrast", "beauty_echo", "beauty_continuity"):
            comparison = (unit.feature_id, frozenset(unit.participants), unit.subregion)
            if comparison in symmetric:
                raise ValueError("Count symmetric comparisons once per attribute")
            symmetric.add(comparison)
        for index, participant in enumerate(unit.participants):
            member = obs.entity(db, event_id, participant)
            if member["subject_id"] != subject_id or member["kind"] == "relationship":
                raise ValueError("Participants must belong to this wearer")
            if index == 0 and member["kind"] != "region":
                raise ValueError("Name the beauty region first")
        cues = deepcopy(inspections.get(unit, {}))
        answer = assess(unit.feature_id, cues)
        if view["usable"] != 1 and answer["status"] not in (
                "not_examined", "not_applicable", "not_observable"):
            raise ValueError("No usable matched view for the proposed cues")
        if answer["status"] == "conflicting":
            raise ValueError("Preserve conflicting captures as separate inspections")
        # A single still cannot supply temporal context. The shared runner
        # can also align multiple frames. Here only one view was supplied.
        if (answer["status"] in ("present", "absent")
                and TEMPORAL_CUES.intersection(cues["observed"])
                and (view["end_ms"] is None or view["edit"] != "continuous"
                     or view["role"] == "replay")):
            raise ValueError("This question needs a continuous clip or aligned sequence")
        row = asdict(unit)
        row["participants"] = list(unit.participants)
        rows.append(dict(row, image_side=image_sides.get(unit), cues=cues, answer=answer,
                         inspected=answer["status"] not in ("not_examined", "not_applicable"),
                         adequate=cues.get("visibility") == "clear" and not cues.get("limitation"),
                         omitted=unit not in inspections))
    return dict(method=METHOD, stage="draft", view=view, mirrored=mirrored, rows=rows)


def attributed_cues(db, event_id, revision, *, kind, date):
    """Supply source metadata from a pinned Phase 3 claim. Kind and publication
    date require a manual source check. Keep the citation at the original scope.
    """
    item = obs.detail(db, event_id, revision)
    if not item["current"] or item["kind"] != "claim":
        raise ValueError("Expected a current source claim")
    return dict(kind=kind, date=date, **{k: item[k] for k in
                ("scope", "source_id", "locator", "statement")})
