"""Freeze one appearance, one configuration and the independently declared inspection roster."""

from .. import observations as obs
from ..observations.storage import dump, one, rows, text, token
from ..observations.support import SIDES, check_evidence, check_question
from .adapters import digest, fields
from .domains import compatible, definition, load
from .evidence import TEMPORAL, motion_tracks, subject_track
from .media import permissions, view_binding
from .prompts import ZONES


def _claim_sources(db, event, claims, target, state, region, side):
    """Authorize before loading any assertion text. Scope checks also run at persistence."""
    rights = {}
    for revision in claims:
        token(revision)
        source = one(db, """SELECT source_id FROM obs_claims JOIN obs_current USING(event_id,revision_id)
            WHERE event_id=? AND revision_id=?""", (event, revision), "Missing or stale source claim")
        key = source["source_id"]
        rights[key] = permissions(db, event, key, "automated_analysis")
    if claims:
        check_evidence(db, event, target, state, region, side, None, "claim", "present",
                       [], claims, None, [], None)
    return rights


def _question(db, event, appearance, state, item):
    fields(item, {"key", "domain", "feature_id", "rule_revision", "entity_id", "region", "zone", "side"},
           {"basis", "qualifier", "family_id", "previous", "claims", "mapping", "pass"})
    q = dict({"basis": "visual", "qualifier": "", "family_id": None,
              "previous": None, "claims": []}, **item)
    key, name, feature = q["key"], q["domain"], q["feature_id"]
    text(key, name, feature, q["entity_id"], q["region"], q["zone"], q["side"], q["basis"])
    if q["qualifier"] != "":
        text(q["qualifier"])
    if q["previous"] is not None:
        token(q["previous"])
    token(q["rule_revision"])
    if q["side"] not in SIDES or q["zone"] not in ZONES or "/" in key:
        raise ValueError("Invalid question key, region or side")
    module = load(name)
    if module is None:
        raise ValueError(f"Missing visual domain {name}")
    rule = definition(name, module, feature)
    saved = obs.rule(db, feature)
    if saved["rule_revision"] != q["rule_revision"] or not compatible(saved, rule):
        raise ValueError(f"Stale or revised recording rule for {feature}")
    if (feature in ("component_material", "interaction", "form_presence")
            or (name == "surfaces" and q["basis"] == "claim")) and not q["qualifier"]:
        raise ValueError("Specify the exact proposition or projection in qualifier")
    target = obs.entity(db, event, q["entity_id"])
    if target["appearance_id"] != appearance:
        raise ValueError("Mismatched appearance")
    participants = check_question(db, event, target, feature, rule, q["region"], q["side"], q["basis"])
    family = None
    if (feature == "family_membership") != (q["family_id"] is not None):
        raise ValueError("Specify a family only for family membership")
    if q["family_id"] is not None:
        text(q["family_id"])
        family = one(db, "SELECT * FROM obs_families WHERE event_id=? AND family_id=?",
                     (event, q["family_id"]), "Unknown design family")
    claims = q["claims"]
    if (not isinstance(claims, list) or any(type(c) is not int for c in claims)
            or len(set(claims)) != len(claims)
            or (q["basis"] == "claim") != bool(claims)):
        raise ValueError("Use exact, distinct source claim revisions on the claim path only")
    rights = _claim_sources(db, event, claims, target, state, q["region"], q["side"])
    stage = "relationships" if participants else "features"
    if feature in TEMPORAL:
        stage = "motion"
    if q["basis"] == "claim":
        stage = "verification"
        fields(q.get("mapping"), {"mapped_by", "cues"})
        text(q["mapping"]["mapped_by"])
        if not isinstance(q["mapping"]["cues"], dict) or not q["mapping"]["cues"]:
            raise ValueError("Supply the scoped source mapping")
    elif "mapping" in q:
        raise ValueError("Keep source mappings separate from visual evidence")
    if q.setdefault("pass", stage) not in ([stage] if claims or stage == "motion"
                                           else [stage, "motion", "composition"]):
        raise ValueError("Invalid question pass")
    return dict(scope=q, target=target, participants=participants, family=family, rule=rule, rights=rights)


def inspect(db, plan):
    """No media I/O. Reject mismatched pins or rights anywhere before the first read."""
    fields(plan, {"author", "appearance_id", "event_id", "views", "questions"}, {"state_id"})
    event, appearance, state = plan["event_id"], plan["appearance_id"], plan.get("state_id")
    text(event, appearance, plan["author"])
    one(db, "SELECT 1 FROM evidence_appearances WHERE event_id=? AND appearance_id=?",
        (event, appearance), "Unknown appearance")
    if state is not None:
        text(state)
        one(db, "SELECT 1 FROM evidence_states WHERE event_id=? AND appearance_id=? AND state_id=?",
            (event, appearance, state), "Unknown state")
    if not isinstance(plan["views"], list) or not isinstance(plan["questions"], list):
        raise ValueError("Supply lists of pinned views and questions")
    bindings, views, skipped, seen, tracks = {}, {}, [], set(), {}
    for i, pin in enumerate(plan["views"], 1):
        fields(pin, {"view_id", "match_revision"}, {"subject_box"})
        text(pin["view_id"])
        token(pin["match_revision"])
        if "subject_box" in pin:
            box = pin["subject_box"]
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(x) not in (int, float) for x in box)
                    or not (0 <= box[0] < box[2] <= 1 and 0 <= box[1] < box[3] <= 1)):
                raise ValueError("Expected normalized subject box [left, top, right, bottom]")
        if pin["view_id"] in seen:
            raise ValueError("Repeated view")
        seen.add(pin["view_id"])
        binding = view_binding(db, event, appearance, state, pin["view_id"], pin["match_revision"])
        key = f"v{i}"
        bindings[key] = binding
        view = binding["view"]
        if binding["mode"] == "withheld":
            skipped.append(dict(pin, kind=binding["lineage"][0]["kind"], usable=view["usable"],
                                limitation=view["limitation"] or "View usability not established"))
            continue
        asset = binding["lineage"][0]
        identity = subject_track(db, event, asset["source_id"], view["capture_id"],
                                 view["subject_id"], asset["kind"], asset["start_ms"])
        track = tracks.setdefault(identity, len(tracks) + 1)
        meta = {k: asset[k] for k in ("kind", "width", "height", "start_ms", "end_ms",
                                      "edit", "phase", "playback", "sha256")}
        meta.update(angle=view["angle"], role=view["role"], track=track,
                    subject=view["subject_id"] if view["subject_count"] > 1 else "sole registered subject",
                    subject_box=pin.get("subject_box"))
        meta["timed_ms"] = None
        if (asset["kind"] == "clip" and asset["edit"] == "continuous" and asset["playback"] == 1
                and asset["timebase_verified"] == 1 and view["role"] == "walk"):
            meta["timed_ms"] = asset["end_ms"] - asset["start_ms"]
        views[key] = meta
    questions, streams = {}, set()
    for item in plan["questions"]:
        details = _question(db, event, appearance, state, item)
        q = details["scope"]
        stream = dump([q[k] for k in ("entity_id", "feature_id", "region", "side", "family_id",
                                       "qualifier", "basis")])
        if stream in streams or q["key"] in questions:
            raise ValueError("Duplicate question key or draft stream")
        streams.add(stream)
        questions[q["key"]] = details
    omitted = [r for r in rows(db, """SELECT m.view_id,m.match_revision,s.kind,v.usable,v.angle,s.source_id
        FROM evidence_current_matches m JOIN evidence_reviews r USING(event_id,view_id,match_revision)
        JOIN evidence_views v USING(event_id,view_id) JOIN evidence_slots s USING(event_id,slot_id)
        WHERE m.event_id=? AND m.appearance_id=? AND r.state_id IS ? ORDER BY m.view_id""",
                                (event, appearance, state)) if r["view_id"] not in seen]
    gaps = [r for r in omitted if r["usable"] != 0] + [r for r in skipped if r["usable"] is None]
    motion_gap = "not_examined" if any(r["kind"] in ("frame", "clip") for r in gaps) else "not_observable"
    return dict(bindings=bindings, views=views, skipped=skipped, omitted=omitted, questions=questions,
                motion=motion_tracks(views), motion_gap=motion_gap,
                visual_gap="not_examined" if gaps else "not_observable")


def pins(scope):
    """Do not put paths, locators, source statements or original media in the run ledger."""
    return dict(inputs=digest(scope), rights={k: v["rights"] for k, v in scope["bindings"].items()},
                claim_rights={k: v["rights"] for k, v in scope["questions"].items() if v["rights"]},
                views=scope["views"], skipped=scope["skipped"], omitted=scope["omitted"],
                motion=scope["motion"])
