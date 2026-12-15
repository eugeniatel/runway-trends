"""D35, D37, D38, D42. Matched visual evidence and narrowly scoped citations."""

import json
import secrets

from .storage import atomic, one, rows, text, token


SIDES = ("left", "right", "both", "central", "unspecified")
_SINGLE_SIDE = {"toe_exposure", "toe_division", "regional_beauty", "garments_side_presence",
                "garments_shoulder_coverage",
                "garments_leg_profile", "styling_cuff_turn", "styling_scrunching",
                "styling_bag_projection"}


def check_question(db, event, target, feature, rule, region, side, basis):
    """Validate the unit even for unanswered questions. Return ordered participants.

    Only structural roles are testable here. An entity label is not evidence
    of a physical identity, a body side or the ownership of a visible form.
    """
    if target["kind"] not in rule["entities"] or basis not in rule["bases"]:
        raise ValueError("Inapplicable entity or evidence basis for this feature")
    if side not in SIDES:
        raise ValueError("Unknown wearer side")
    unit = rule["unit"].lower()
    lateral = (feature in _SINGLE_SIDE or "footwear side" in unit or "one digit" in unit)
    if feature.startswith("beauty_") and basis == "visual":
        from ..beauty.sweep import REGIONS, TESTS

        if feature in TESTS:
            area = TESTS[feature].area
            # Free-form subregions remain valid. For known paired anatomical
            # regions, the center cannot substitute for a wearer side.
            lateral |= (area in ("eye", "brow", "lashes", "nails")
                        or region in REGIONS.get(area, ("", ""))[1].split())
            if side not in ("left", "right", "central"):
                raise ValueError("Specify a single wearer side or center for beauty")
    if lateral and side not in ("left", "right"):
        raise ValueError("Specify one wearer side for this question")
    if feature == "styling_asymmetry" and side != "both":
        raise ValueError("Specify both wearer sides for asymmetry")
    if target["kind"] != "relationship":
        return []
    predicate = target["label"]
    if feature not in (predicate, "family_membership"):
        raise ValueError("Mismatched relationship predicate")
    key = (event, target["entity_id"])
    relation = one(db, """SELECT endpoints FROM obs_relationships WHERE event_id=?
                       AND relationship_id=? AND predicate=?""", (*key, predicate),
                   "Unregistered relationship")
    members = rows(db, """SELECT e.* FROM obs_participants p
        JOIN obs_entities e USING(event_id,appearance_id,entity_id)
        WHERE p.event_id=? AND p.relationship_id=? ORDER BY p.position""", key)
    if (len(members) < 2 or [m["entity_id"] for m in members] != json.loads(relation["endpoints"])
            or any(m["subject_id"] != target["subject_id"] or m["kind"] == "relationship"
                   or m["appearance_id"] != target["appearance_id"] for m in members)):
        raise ValueError("Expected ordered, localized participants of one wearer and appearance")
    if (predicate in ("attachment", "interaction", "layering")
            or predicate.startswith(("beauty_", "geometry_", "styling_", "surfaces_"))):
        if len(members) != 2:
            raise ValueError("Expected exactly two participants for this relationship")
    if predicate.startswith("beauty_") and members[0]["kind"] != "region":
        raise ValueError("Name the beauty region first")
    return members


def check_blind(db, event_id, appearance_id, reviewer):
    text(event_id, appearance_id, reviewer)
    one(db, """SELECT 1 FROM evidence_appearances WHERE event_id=? AND appearance_id=?""",
        (event_id, appearance_id), "Unknown appearance")
    if db.execute("""SELECT 1 FROM obs_readings r JOIN obs_revisions h USING(event_id,revision_id)
        WHERE r.event_id=? AND r.appearance_id=? AND h.author=? AND r.stage<>'blind'
        UNION ALL SELECT 1 FROM obs_claims c JOIN obs_revisions h USING(event_id,revision_id)
        WHERE c.event_id=? AND (c.appearance_id=? OR c.scope='collection') AND h.author=?
        UNION ALL SELECT 1 FROM evidence_reviews WHERE event_id=? AND appearance_id=? AND reviewer=?
        UNION ALL SELECT 1 FROM evidence_assessments a JOIN evidence_targets t USING(event_id,target_id)
        WHERE a.event_id=? AND t.appearance_id=? AND a.reviewer=?""",
                  (event_id, appearance_id, reviewer) * 4).fetchone():
        raise ValueError("Reviewer previously contributed outside blind review")


@atomic
def blind_packet(db, event_id, appearance_id, *, reviewer):
    """Return reviewer-specific opaque references, even when no proposals exist.

    A trusted operator pairs these tokens with permitted, de-identified visuals.
    No media, locators, proposed entities, labels, captions or prior answers are
    sent. This API does not authenticate users or prove a reviewer is unexposed.
    """
    check_blind(db, event_id, appearance_id, reviewer)
    matches = rows(db, """SELECT m.* FROM evidence_current_matches m
        JOIN evidence_views v USING(event_id,view_id)
        WHERE m.event_id=? AND m.appearance_id=? AND v.usable IS NOT 0
          AND NOT EXISTS (SELECT 1 FROM obs_blind_views b
              WHERE b.event_id=m.event_id AND b.appearance_id=m.appearance_id
                AND b.view_id=m.view_id AND b.match_revision=m.match_revision AND b.reviewer=?)""",
                   (event_id, appearance_id, reviewer))
    for m in matches:
        db.execute("""INSERT INTO obs_blind_views
            (token,reviewer,event_id,appearance_id,view_id,match_revision,capture_id)
            VALUES (?,?,?,?,?,?,?)""",
                   (secrets.token_hex(24), reviewer, event_id, appearance_id, m["view_id"],
                    m["match_revision"], m["capture_id"]))
    return rows(db, """SELECT b.token FROM obs_blind_views b
        JOIN evidence_current_matches USING(event_id,appearance_id,view_id,match_revision,capture_id)
        WHERE b.event_id=? AND b.appearance_id=? AND b.reviewer=? ORDER BY b.token""",
                (event_id, appearance_id, reviewer))


def packet_key(db, event_id, appearance_id, *, reviewer):
    """Operator only. Resolve current references after checking evaluation rights.

    Other uses, e.g. storage, require separate permissions. Never send the key
    to a blind reviewer. This does not retrieve, alter or deliver any assets.
    """
    from ..evidence import require_use

    text(event_id, appearance_id, reviewer)
    key = rows(db, """SELECT b.token,b.view_id,b.match_revision,s.source_id,s.locator
        FROM obs_blind_views b
        JOIN evidence_current_matches USING(event_id,appearance_id,view_id,match_revision,capture_id)
        JOIN evidence_views v USING(event_id,view_id)
        JOIN evidence_slots s USING(event_id,slot_id)
        WHERE b.event_id=? AND b.appearance_id=? AND b.reviewer=? ORDER BY b.token""",
               (event_id, appearance_id, reviewer))
    for source in {row["source_id"] for row in key}:
        require_use(db, event_id, source, "evaluation")
    for source, in db.execute("""SELECT DISTINCT s.source_id FROM obs_blind_views b
        JOIN evidence_current_matches USING(event_id,appearance_id,view_id,match_revision,capture_id)
        JOIN evidence_ancestors a USING(event_id,view_id)
        JOIN evidence_views v ON v.event_id=b.event_id AND v.view_id=a.ancestor_id
        JOIN evidence_slots s ON s.event_id=v.event_id AND s.slot_id=v.slot_id
        WHERE b.event_id=? AND b.appearance_id=? AND b.reviewer=?""",
                              (event_id, appearance_id, reviewer)):
        require_use(db, event_id, source, "derivatives")
        require_use(db, event_id, source, "evaluation")
    return key


def _visual(db, event_id, appearance, state_id, side, reviewer, item):
    from ..visual.evidence import subject_track

    if not isinstance(item, dict):
        raise ValueError("Expected a visual evidence object")
    fields = {"clue", "visibility", "role", "side", "limitation"}
    if reviewer:
        if set(item) - fields - {"token"}:
            raise ValueError("Blind submissions can only cite issued tokens")
        text(item.get("token"))
        issued = one(db, """SELECT view_id,match_revision FROM obs_blind_views
            WHERE event_id=? AND appearance_id=? AND reviewer=? AND token=?""",
                     (event_id, appearance, reviewer, item["token"]), "Invalid blind token")
        view, match = issued["view_id"], issued["match_revision"]
    else:
        if set(item) - fields - {"view_id", "match_revision"}:
            raise ValueError("Unexpected visual evidence fields")
        view, match = item.get("view_id"), item.get("match_revision")
        text(view)
        token(match)
    m = one(db, """SELECT m.capture_id,r.state_id,r.role,v.usable,v.angle,v.subject_id,
        s.source_id,s.kind,s.start_ms,s.end_ms,s.edit,s.phase,s.parent_id,src.availability
        FROM evidence_current_matches m
        JOIN evidence_reviews r USING(event_id,view_id,match_revision)
        JOIN evidence_views v USING(event_id,view_id)
        JOIN evidence_slots s USING(event_id,slot_id,capture_id)
        JOIN evidence_sources src USING(event_id,source_id)
        WHERE m.event_id=? AND m.appearance_id=? AND m.view_id=? AND m.match_revision=?""",
            (event_id, appearance, view, match), "Stale or mismatched evidence")
    if state_id is not None and state_id != m["state_id"]:
        raise ValueError("The match must establish this state")
    clue, visibility = item.get("clue"), item.get("visibility")
    role = item.get("role", "support")
    seen_side = item.get("side", "unspecified" if side == "both" else side)
    text(clue, visibility, role, seen_side)
    if seen_side not in SIDES or role not in ("support", "challenge", "context"):
        raise ValueError("Unknown evidence side or role")
    if ((side in ("left", "right") and seen_side not in (side, "both"))
            or (side == "central" and seen_side != side)
            or (side == "both" and seen_side == "central")):
        raise ValueError("Evidence for a different side")
    if visibility != "clear" or item.get("limitation") is not None:
        text(item.get("limitation"))
    if visibility in {"clear", "partial", "conflicting"}:
        if m["usable"] != 1 or m["availability"] in ("unavailable", "inadequate"):
            raise ValueError("An unusable view cannot establish a reading")
        if m["parent_id"] is not None and db.execute("""SELECT 1 FROM evidence_ancestors a
            JOIN evidence_views v ON v.event_id=a.event_id AND v.view_id=a.ancestor_id
            JOIN evidence_slots s ON s.event_id=v.event_id AND s.slot_id=v.slot_id
            JOIN evidence_sources src ON src.event_id=s.event_id AND src.source_id=s.source_id
            WHERE a.event_id=? AND a.view_id=? AND src.availability IN ('unavailable','inadequate')""",
                                                     (event_id, view)).fetchone():
            raise ValueError("An unavailable ancestor cannot establish a reading")
    m["track"] = subject_track(db, event_id, m["source_id"], m["capture_id"],
                               m["subject_id"], m["kind"], m["start_ms"])
    return dict(view_id=view, match_revision=match, capture_id=m["capture_id"],
                token=item.get("token"), clue=clue, visibility=visibility, role=role,
                side=seen_side, limitation=item.get("limitation"), state_id=m["state_id"], view=m)


def _sources(db, event_id, target, claims, region, side, state_id):
    sources = set()
    for revision in claims:
        token(revision)
        claim = one(db, """SELECT c.* FROM obs_claims c JOIN obs_current USING(event_id,revision_id)
            WHERE c.event_id=? AND c.revision_id=?""", (event_id, revision),
                    "Missing or stale source claim")
        if (claim["appearance_id"] != target["appearance_id"] or
                claim["region"] not in (None, region) or claim["side"] not in (None, side) or
                claim["state_id"] not in (None, state_id) or
                (claim["scope"] == "appearance" and target["kind"] != "appearance") or
                (claim["scope"] == "entity" and claim["entity_id"] != target["entity_id"])):
            raise ValueError("Claim cannot be extended beyond its stated scope")
        sources.add(claim["source_id"])
    return sources


def check_evidence(db, event_id, target, state_id, region, side, reviewer, basis, status,
                   evidence, claims, negative_coverage, alternatives, missing, *,
                   feature_id=None, qualifier="", value=None, cues=None, motion=False):
    if (status == "absent") != (negative_coverage is not None):
        raise ValueError("Document inspected negative coverage for absence only")
    if status == "not_examined" and (evidence or claims):
        raise ValueError("An unexamined reading cannot cite inspection evidence")
    if status == "indeterminate" and (not alternatives or not missing):
        raise ValueError("Preserve the alternative and the missing discriminator")
    if status == "not_observable" and not missing:
        raise ValueError("State which evidence is missing or unusable")
    if not (evidence or claims) and status not in {"not_examined", "not_observable", "not_applicable"}:
        raise ValueError("This state requires evidence")
    if (basis == "visual" and claims) or (basis == "claim" and evidence):
        raise ValueError("Separate source claims and visual evidence")
    if basis == "claim":
        sources = _sources(db, event_id, target, claims, region, side, state_id)
        if status == "conflicting" and len(sources) < 2:
            raise ValueError("Preserve the disagreeing sources")
        return []
    links = [_visual(db, event_id, target["appearance_id"], state_id, side, reviewer, item)
             for item in evidence]
    if len({v["state_id"] for v in links}) > 1:
        raise ValueError("Keep observations of different configurations separate")
    if status in ("present", "absent", "not_applicable") and any(
            v["role"] == "challenge" or v["visibility"] == "conflicting" for v in links):
        raise ValueError("Address contradictory evidence before resolving")
    clear = {v["side"] for v in links if v["visibility"] == "clear" and v["role"] == "support"}
    if status in {"present", "absent"} and not clear:
        raise ValueError("A resolved visual answer requires a clear supporting cue")
    if (side == "both" and (status == "absent" or
            (status == "present" and feature_id == "styling_asymmetry"))
            and "both" not in clear and not {"left", "right"} <= clear):
        raise ValueError("Inspect both sides for this bilateral answer")
    usable = [v for v in links if v["visibility"] in ("clear", "partial", "conflicting")]
    if status == "indeterminate" and not usable:
        raise ValueError("Indeterminacy requires relevant evidence")
    if status == "conflicting":
        supports = {v["capture_id"] for v in usable if v["role"] == "support"}
        challenges = {v["capture_id"] for v in usable if v["role"] == "challenge"}
        if not supports or not challenges or len(supports | challenges) < 2:
            raise ValueError("Preserve competing readings from distinct captures")
    if feature_id is not None:
        from ..visual.evidence import check_support

        check_support(db, event_id, feature_id, state_id, qualifier, status, value, links,
                      cues=cues, motion=motion)
    for link in links:
        del link["view"]
    return links


def save_evidence(db, event_id, revision, links):
    db.executemany("""INSERT INTO obs_evidence
        (event_id,revision_id,view_id,match_revision,capture_id,clue,visibility,role,side,limitation,token)
        VALUES (:event_id,:revision,:view_id,:match_revision,:capture_id,:clue,:visibility,:role,:side,
                :limitation,:token)""",
                   [dict(link, event_id=event_id, revision=revision) for link in links])
