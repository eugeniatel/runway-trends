"""Offline permission, identity and scope checks. No network calls."""

import json
from unittest.mock import patch

from runway_core import evidence as ev, observations as obs, visual
from .test_phase4a_visual import EVENT, PIXELS, VisualCase


class Retriever:
    version = "fixture-1"

    def __init__(self):
        self.calls = []
        self.data = b"synthetic detail"

    def __call__(self, url):
        self.calls.append(url)
        return self.data


class Media(VisualCase):
    def test_all_rights_checked_before_first_read_or_dispatch(self):
        self.source("other")
        self.allow("other", "storage")
        self.extra(source="other")
        model = visual.FixtureAdapter(self.fixture)
        with patch("runway_core.visual.runner.read_media") as read, patch.object(model, "respond") as send:
            for decision, expiry in (("unknown", None), ("denied", None), ("allowed", "2000-01-01")):
                self.allow("other", "automated_analysis", decision=decision, expires=expiry)
                with self.assertRaisesRegex(PermissionError, "other"):
                    visual.run(self.db, self.plan, model)
            self.allow("other", "automated_analysis")
            self.allow("gallery", "storage", decision="denied")
            with self.assertRaisesRegex(PermissionError, "storage"):
                visual.run(self.db, self.plan, model)
            read.assert_not_called()
            send.assert_not_called()

    def test_revocation_and_regrant_require_new_plan(self):
        state = self.execute(through="sweep")
        self.allow("gallery", "automated_analysis", decision="denied")
        with patch("runway_core.visual.runner.read_media") as read:
            with self.assertRaisesRegex(PermissionError, "automated_analysis"):
                visual.resume(self.db, state["run_id"], visual.FixtureAdapter(self.fixture))
            self.allow("gallery", "automated_analysis")
            with self.assertRaisesRegex(ValueError, "permission"):
                visual.resume(self.db, state["run_id"], visual.FixtureAdapter(self.fixture), retry=True)
            read.assert_not_called()
        self.assertFalse(obs.history(self.db, EVENT))
        self.assertNotEqual(self.execute()["run_id"], state["run_id"])

    def test_media_substitution_before_resumption_stops_dispatch(self):
        state = self.execute(through="boundaries")
        self.image.write_bytes(b"wrong file")
        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond") as respond:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                visual.resume(self.db, state["run_id"], model)
            respond.assert_not_called()
        self.image.write_bytes(PIXELS)
        self.assertEqual(visual.resume(self.db, state["run_id"], model, retry=True)["status"], "completed")

    def test_offline_retrieval_has_explicit_rights_identity_and_version(self):
        self.source("other")
        self.allow("other", "automated_analysis")
        url = "https://example.invalid/detail"
        self.extra(source="other", local=False, asset_url=url)
        stub = Retriever()
        with self.assertRaisesRegex(PermissionError, "retrieval"):
            self.execute(retrieve=stub)
        self.assertFalse(stub.calls)
        self.allow("other", "retrieval")
        with self.assertRaisesRegex(ValueError, "offline retriever"):
            self.execute()
        stub.data = b"not matched"
        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond") as dispatch:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                visual.run(self.db, self.plan, model, retrieve=stub)
            dispatch.assert_not_called()
        stub.data = b"synthetic detail"
        state = self.execute(retrieve=stub, retry=True)
        self.assertEqual(stub.calls, [url, url])
        self.assertEqual(state["manifest"]["models"]["retriever"], stub.version)

    def test_derivative_rechecks_parent_permissions_and_preserves_capture(self):
        self.source("cropper")
        self.allow("cropper", "storage", "automated_analysis")
        self.allow("gallery", "derivatives")
        self.extra(source="cropper", subject="foreground", kind="crop", parent_id="still")
        self.plan["views"].pop(0)
        for action in ("derivatives", "automated_analysis"):
            self.allow("gallery", action, decision="denied")
            with patch("runway_core.visual.runner.read_media") as read:
                with self.assertRaisesRegex(PermissionError, action):
                    self.execute()
                read.assert_not_called()
            self.allow("gallery", action)
        self.execute()
        link = self.db.execute("SELECT view_id,capture_id FROM obs_evidence").fetchone()
        capture = self.db.execute("SELECT capture_id FROM evidence_views WHERE view_id='front'").fetchone()[0]
        self.assertEqual(link, ("side", capture))

    def test_wrong_subject_or_missing_digest_blocks_before_dispatch(self):
        self.extra(appearance="b")
        with self.assertRaisesRegex(ValueError, "appearance"):
            self.execute()
        self.plan["views"].pop()
        self.extra(view="missing", data=b"")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.execute()

    def test_group_frame_uses_one_matched_subject_and_preserves_normalized_box(self):
        path = self.root / "group"
        path.write_bytes(b"group")
        self.add_slot(dict(slot_id="group", source_id="gallery", kind="photo", locator="urn:group",
                           local_path=str(path), views=[
                               dict(view_id="near", subject_id="foreground", usable=True),
                               dict(view_id="far", subject_id="background", usable=True)]), b"group")
        self.match("near")
        self.match("far", appearance="b")
        self.plan["views"] = [dict(view_id="near", match_revision=1, subject_box=[0, 0, 1.1, 1])]
        with self.assertRaisesRegex(ValueError, "subject box"):
            self.execute()
        self.plan["views"][0]["subject_box"] = [0.1, 0, 0.6, 1]
        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond", wraps=model.respond) as calls:
            visual.run(self.db, self.plan, model)
        for call in calls.call_args_list:
            view = call.args[0]["views"]["v1"]
            self.assertEqual(view["subject"], "foreground")
            self.assertEqual(view["subject_box"], [0.1, 0, 0.6, 1])
        self.assertEqual(self.db.execute("SELECT view_id FROM obs_evidence").fetchall(), [("near",)])

    def film(self, edit="continuous", playback=1, verified=True):
        self.source("film", medium="video")
        self.allow("film", "storage", "automated_analysis")
        self.extra(view="clip", source="film", data=b"synthetic clip", kind="clip",
                   capture_id="walk", edit=edit, start_ms=100, end_ms=600,
                   playback=playback, timebase_verified=verified)
        self.question("swing", "geometry_movement", "shoe", "geometry")
        scan = dict(zone="ankles_feet", view="v2", side="left", visibility="clear",
                    clue="Tracked top edge changes position")
        self.fixture["motion"] = dict(readings=[scan])
        self.fixture["verification"]["readings"].append(scan)
        self.fixture["motion/swing"] = dict(
            cues=dict(visibility="clear", signs=["same_edge", "continuous", "local_reference",
                                                "viewpoint_checked", "shifts"]),
            evidence=[dict(view="v2", side="left", visibility="clear", role="support", clue=scan["clue"])])
        self.fixture["check/swing"] = dict(verdict="consistent", reason="Same tracked edge")

    def test_motion_pass_routes_only_usable_intervals(self):
        self.film()
        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond", wraps=model.respond) as calls:
            state = visual.run(self.db, self.plan, model)
        motion = [c.args[0] for c in calls.call_args_list if c.args[0]["call"].startswith("motion")]
        self.assertEqual(len(motion), 2)
        for request in motion:
            self.assertEqual(list(request["views"]), ["v2"])
            self.assertEqual(request["views"]["v2"]["timed_ms"], 500)
        self.assertEqual(state["completed"]["motion"]["tracks"], [["v2"]])
        self.assertEqual(obs.current(self.db, EVENT, feature_id="geometry_movement")[0]["status"], "present")

    def test_reject_cut_as_motion_or_still_as_interval(self):
        self.film(edit="cut")
        state = self.execute()
        self.assertFalse(state["completed"]["motion"]["tracks"])
        self.assertEqual(obs.current(self.db, EVENT, feature_id="geometry_movement")[0]["status"],
                         "not_observable")

    def test_matched_but_omitted_motion_remains_unexamined(self):
        self.film()
        self.plan["views"].pop()
        self.fixture["verification"]["readings"].pop()
        state = self.execute()
        self.assertEqual(state["completed"]["motion"]["inspection"], "not_examined")
        self.assertEqual(obs.current(self.db, EVENT, feature_id="geometry_movement")[0]["status"],
                         "not_examined")

    def test_reject_motion_samples_outside_the_matched_interval(self):
        from runway_core import styling

        self.film()
        self.add("part", "component")
        obs.add_relationship(self.db, EVENT, "pair", "styling_motion", ["part", "shoe"])
        self.question("layers", "styling_motion", "pair", "styling")
        cues = next(x["cues"] for x in styling.examples() if x["feature_id"] == "styling_motion")
        self.fixture["motion/layers"] = dict(self.fixture["motion/swing"], cues=cues)
        self.fixture["check/layers"] = self.fixture["check/swing"]
        cues["samples"][-1]["ms"] = 601
        with self.assertRaisesRegex(ValueError, "supported interval"):
            self.execute()
        cues["samples"][-1]["ms"] = 500
        self.assertEqual(self.execute()["status"], "completed")

    def test_unverified_timing_withholds_duration(self):
        self.film(verified=False)
        self.fixture["motion/swing"]["evidence"][0]["view"] = "v1"
        with self.assertRaisesRegex(ValueError, "view"):
            self.execute()
        self.fixture["motion/swing"]["evidence"][0]["view"] = "v2"
        state = self.execute()
        self.assertIsNone(state["manifest"]["settings"]["pins"]["views"]["v2"]["timed_ms"])

    def test_frames_must_share_subject_capture_and_different_instants(self):
        self.source("film", medium="video")
        self.allow("film", "storage", "automated_analysis")
        for i, (capture, time) in enumerate([("a", 1), ("b", 2), ("a", 1), ("a", 3)]):
            self.extra(view=f"frame{i}", source="film", kind="frame", data=f"image{i}".encode(),
                       capture_id=capture, edit="continuous", start_ms=time)
        self.fixture["motion"] = dict(readings=[])
        state = self.execute(through="motion")
        self.assertEqual(state["completed"]["motion"]["tracks"], [["v2", "v4", "v5"]])
        self.assertEqual(state["completed"]["motion"]["inspection"], "not_examined")


class Attribution(VisualCase):
    def setup_claim(self, scope="entity"):
        self.source("note", "document")
        self.add("upper", "component")
        self.statement = "Synthetic upper is cotton."
        rev = obs.add_claim(self.db, EVENT, "material", source_id="note", locator="urn:fixture",
                            scope=scope, author="source operator", reason="fixture", statement=self.statement,
                            entity_id="upper" if scope == "entity" else None,
                            appearance_id=None if scope == "collection" else "a")
        return self.question("reported", "component_material", "upper", "surfaces",
                             basis="claim", qualifier="cotton", claims=[rev],
                             mapping=dict(mapped_by="fixture operator", cues=dict(
                                 dimension="fiber", item_matched=True, assertion="states", reported="cotton")))

    def test_rights_first_then_hydrate_claim_without_leaking_it_to_model(self):
        q = self.setup_claim()
        with self.assertRaisesRegex(PermissionError, "automated_analysis"):
            self.execute()
        self.allow("note", "automated_analysis")
        model = visual.FixtureAdapter(self.fixture)
        with patch.object(model, "respond", wraps=model.respond) as calls:
            visual.run(self.db, self.plan, model)
        self.assertNotIn("cotton", json.dumps([x.args for x in calls.call_args_list]))
        visual_row, = obs.current(self.db, EVENT)
        self.assertEqual(visual_row["feature_id"], "toe_exposure")
        claim_row, = obs.current(self.db, EVENT, basis="claim")
        self.assertEqual((claim_row["stage"], claim_row["value"]), ("draft", "cotton"))
        obs.add_claim(self.db, EVENT, "material", source_id="note", locator="urn:fixture",
                      scope="entity", author="operator", reason="corrected", statement="Revised",
                      entity_id="upper", appearance_id="a", previous=q["claims"][0])
        self.assertFalse(obs.current(self.db, EVENT, basis="claim"))
        self.assertEqual(len(obs.current(self.db, EVENT)), 1)

    def test_wrong_claim_scope_rejected_before_any_media_read(self):
        self.setup_claim("collection")
        self.allow("note", "automated_analysis")
        with patch("runway_core.visual.runner.read_media") as read:
            with self.assertRaisesRegex(ValueError, "scope"):
                self.execute()
            read.assert_not_called()

    def test_claim_text_cannot_be_replaced(self):
        q = self.setup_claim()
        self.allow("note", "automated_analysis")
        q["mapping"]["cues"]["statement"] = "other item"
        with self.assertRaisesRegex(ValueError, "Mapping"):
            self.execute()
        self.assertFalse(obs.current(self.db, EVENT))
