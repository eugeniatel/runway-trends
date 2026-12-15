"""Evidence requirements shared by visual proposals and observation recording.

Only metadata from current matched subject views enters a track. No model
assertion of a match, turn, projection or continuous shot creates one.
"""

from collections import defaultdict
import json

from ..observations.storage import rows


# Questions routed to the motion pass by default. Reflectance questions also
# inspect stills, so their interval requirements are checked at resolution.
TEMPORAL = {"geometry_movement", "surfaces_flutter", "surfaces_recovery", "surfaces_reveal",
            "surfaces_motif_motion", "styling_motion", "styling_action", "beauty_hair_motion",
            "beauty_ornament_motion", "beauty_reconfiguration"}
_PROJECTION = {"interaction", "styling_extension", "styling_framing", "styling_bag_projection",
               "geometry_component_relation", "beauty_overlap", "beauty_outline",
               "beauty_lip_darker", "surfaces_color_sample"}


class MissingInterval(ValueError):
    """An instantaneous observation may survive, but temporal support is missing."""

    def __init__(self, reason, available):
        super().__init__(reason)
        self.available = available


def subject_track(db, event, source, capture, subject, kind, start_ms):
    """Keep frames on opposite sides of a registered edit in separate tracks.

    Look beyond the submitted citations. Omitting a known cut or replay
    from the plan cannot turn its endpoints into an uninterrupted shot.
    """
    boundary = None
    if kind == "frame":
        boundary = db.execute("""SELECT max(s.start_ms) FROM evidence_slots s
            JOIN evidence_views v USING(event_id,slot_id,capture_id)
            LEFT JOIN evidence_reviews r ON r.event_id=v.event_id AND r.view_id=v.view_id
              AND r.match_revision=(SELECT max(h.match_revision) FROM evidence_reviews h
                  WHERE h.event_id=v.event_id AND h.view_id=v.view_id)
            WHERE s.event_id=? AND s.source_id=? AND s.capture_id=? AND v.subject_id=?
              AND s.start_ms<=? AND (s.edit IN ('cut','replay','edited','slow_motion')
                                     OR r.role='replay')""",
                              (event, source, capture, subject, start_ms)).fetchone()[0]
    return source, capture, subject, boundary


def motion_tracks(views):
    """Distinct source instants on one continuous subject track, or one clip.

    A finale can show motion within its own shot. It cannot extend the walk.
    Unknown time bases allow qualitative comparison only (D60).
    """
    clips, frames = [], defaultdict(list)
    for key, meta in views.items():
        if meta["edit"] != "continuous" or meta["role"] == "replay":
            continue
        if meta["kind"] == "clip":
            clips.append([key])
        elif meta["kind"] == "frame":
            frames[meta["track"], meta["role"]].append(key)
    for group in frames.values():
        if len({views[key]["start_ms"] for key in group}) > 1:
            clips.append(sorted(group, key=lambda k: views[k]["start_ms"]))
    return clips


def _interval(views, times, turn, instants):
    longest = 0
    for group in motion_tracks(views):
        if turn and not any((views[k]["phase"] or "").strip().casefold() == "turn" for k in group):
            continue
        first = views[group[0]]
        if first["kind"] == "clip":
            if all(first["start_ms"] <= t <= first["end_ms"] for t in times):
                return
        else:
            available = {views[k]["start_ms"] for k in group}
            longest = max(longest, len(available))
            if len(available) >= instants and times <= available:
                return
    if times:
        raise ValueError("Motion needs a supported interval and samples from one track")
    need = " including a registered turn" if turn else ""
    raise MissingInterval(f"Need a continuous clip or {instants} distinct aligned frames{need} "
                          "on one supported subject track.", longest)


def _projection(db, event, qualifier, views):
    if len(views) != 1:
        raise ValueError("Keep one clear supporting projection for this question")
    if not qualifier or qualifier in views:
        return
    # Qualifiers can also describe a dimension or reference. When the
    # qualifier names a registered view or known angle it must agree.
    angle = next(iter(views.values()))["angle"]
    if (qualifier in ("front", "back", "side", "three_quarter")
            and angle not in (None, "unknown", qualifier)):
        raise ValueError("The projection disagrees with the registered angle")
    if db.execute("SELECT 1 FROM evidence_views WHERE event_id=? AND view_id=?",
                  (event, qualifier)).fetchone():
        raise ValueError("The named projection must be the supporting view")


def check_support(db, event, feature, state, qualifier, status, value, links, *,
                  cues=None, motion=False):
    """Check the resolved claim against pinned clear support, never context.

    Multiview context can inform the inspection. Unresolved answers do not
    require the very discriminator that was unavailable.
    """
    if (links and (feature.startswith("beauty_") or feature in TEMPORAL | _PROJECTION)
            and links[0]["state_id"] != state):
        raise ValueError("Pin the same state as the matched evidence")
    if status not in ("present", "absent") and not (motion and status == "not_applicable"):
        return
    views = {v["view_id"]: v["view"] for v in links
             if v["role"] == "support" and v["visibility"] == "clear"}
    if feature in _PROJECTION:
        _projection(db, event, qualifier, views)
    if feature == "beauty_hair_below_shoulder" and not any(
            v["angle"] == "back" for v in views.values()):
        raise ValueError("A rear hair endpoint needs a registered back view")
    _check_interval(db, event, feature, status, value, views, cues, motion)


def _check_interval(db, event, feature, status, value, views, cues, motion):
    # A later, finer-grained edit record can contradict a continuous clip.
    # Disqualify only that interval. Independent clips remain available.
    for view in views.values():
        if view["kind"] == "clip" and view["edit"] == "continuous":
            boundary = subject_track(db, event, view["source_id"], view["capture_id"],
                                     view["subject_id"], "frame", view["end_ms"] - 1)[-1]
            if boundary is not None and boundary > view["start_ms"]:
                view["edit"] = "cut"
    if (feature == "beauty_concealment" and len({v["capture_id"] for v in views.values()}) < 2
            and not motion_tracks(views)):
        raise ValueError("Include the distinct matched reference for this concealment comparison")
    cues = cues or {}
    required = set()
    if feature.startswith("beauty_"):
        from ..beauty.rules import TESTS

        if feature in TESTS:
            test = TESTS[feature]
            required.update(test.context.split())
            if status == "present":
                required.update(test.positive.split())
    turn = "matched_turn" in required
    temporal = (motion or feature in TEMPORAL or turn
                or bool({"matched_frames", "continuous_sequence"} & required)
                or cues.get("load") == "suspended_in_motion"
                or (feature == "geometry_use" and
                    (value != "access" or "continuous_action" in cues.get("signs", ()))))
    if temporal:
        # A before/transition/after judgment or a return cannot be supported
        # by two endpoints. Repeated movements need two separate comparisons.
        terms = set((value or "").split(", "))
        instants = 2
        if (feature in ("beauty_reconfiguration", "surfaces_recovery") and status == "present"
                or "return" in terms or "temporary displacement with return" in terms):
            instants = 3
        if "recurrence" in terms or "recurring relative movement" in terms:
            instants = 4
        _interval(views, {sample["ms"] for sample in cues.get("samples", [])}, turn, instants)


def _draft_context(db, run_id):
    """Recover sample times and cue-specific requirements from the exact draft."""
    steps = {step: json.loads(raw) for step, raw in db.execute("""
        SELECT step,result_json FROM analysis_events WHERE run_id=? AND kind='completed'
        AND step IN ('features','relationships','composition','motion','verification')""", (run_id,))}
    final = steps.pop("verification", None)
    if not isinstance(final, dict) or not isinstance(final.get("drafts"), dict):
        return {}
    return {final["drafts"][key]: ((question.get("response") or {}).get("cues"), step == "motion")
            for step, data in steps.items() if isinstance(data, dict)
            for key, question in data.get("questions", {}).items() if key in final["drafts"]}


def temporal_changes(db, event, revision_id=None):
    """Recheck temporal support in addition to the immutable obs_invalid graph.

    Uncited edits can split a cited track without changing either match pin.
    Follow only observation-ledger links here. The measurement ledger resolves
    its own pins separately, so checking a reading cannot recurse into a count.
    """
    from ..beauty.rules import TESTS

    # Older recording paths could accept a still as proof of a temporal
    # property. Recheck those questions even if they never cited video.
    temporal = TEMPORAL | {"beauty_concealment", "geometry_use"} | {
        feature for feature, rule in TESTS.items()
        if {"matched_turn", "matched_frames", "continuous_sequence"}.intersection(
            (rule.context + " " + rule.positive).split())}
    placeholders = ",".join("?" for _ in temporal)
    sql = f"""SELECT r.revision_id,r.feature_id,r.status,r.value,h.run_id,e.view_id,
                    s.source_id,s.capture_id,s.kind,s.edit,s.start_ms,s.end_ms,s.phase,
                    v.subject_id,m.role
        FROM obs_readings r JOIN obs_revisions h USING(event_id,revision_id)
        JOIN obs_evidence e USING(event_id,revision_id)
        JOIN evidence_views v USING(event_id,view_id,capture_id)
        JOIN evidence_slots s USING(event_id,slot_id,capture_id)
        JOIN evidence_reviews m USING(event_id,view_id,match_revision)
        WHERE r.event_id=? AND r.basis='visual' AND r.status IN ('present','absent','not_applicable')
          AND e.visibility='clear' AND e.role='support'
          AND (s.kind IN ('frame','clip') OR r.feature_id IN ({placeholders}))"""
    args = (event, *sorted(temporal))
    if revision_id is not None:
        sql += """ AND r.revision_id IN (WITH RECURSIVE ancestry(id) AS (
            SELECT ? UNION SELECT d.input_id FROM ancestry a JOIN obs_dependencies d
                ON d.revision_id=a.id WHERE d.event_id=?) SELECT id FROM ancestry)"""
        args += (revision_id, event)
    grouped, contexts = defaultdict(dict), {}
    for view in rows(db, sql, args):
        view["track"] = subject_track(db, event, view["source_id"], view["capture_id"],
                                      view["subject_id"], view["kind"], view["start_ms"])
        grouped[view["revision_id"]][view["view_id"]] = view
    invalid = defaultdict(list)
    for source, views in sorted(grouped.items()):
        item = next(iter(views.values()))
        run = item["run_id"]
        if run and run not in contexts:
            contexts[run] = _draft_context(db, run)
        cues, motion = contexts.get(run, {}).get(source, (None, False))
        if item["status"] == "not_applicable" and not motion:
            continue
        try:
            _check_interval(db, event, item["feature_id"], item["status"], item["value"],
                            views, cues, motion)
        except ValueError:
            cause = dict(cause_id=source, cause="temporal_support")
            if revision_id is not None:
                invalid[revision_id].append(cause)
                continue
            for (key,) in db.execute("""WITH RECURSIVE affected(id) AS (
                    SELECT ? UNION SELECT d.revision_id FROM affected a JOIN obs_dependencies d
                        ON d.input_id=a.id WHERE d.event_id=?) SELECT id FROM affected""", (source, event)):
                invalid[key].append(cause)
    return dict(invalid)
