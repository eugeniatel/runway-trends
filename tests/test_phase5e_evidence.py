"""Synthetic checks at both entry points. No real media or reviewer decisions."""

from unittest.mock import patch

from runway_core import beauty, evidence, observations as obs, visual
from runway_core.visual import media
from tests.test_phase4a_visual import EVENT, VisualCase


GLOSS = "beauty_lip_gloss"


def cues(feature, negative=False):
    test = beauty.TESTS[feature]
    observed = test.context.split() + (test.negative if negative else test.positive).split()
    result = dict(visibility="clear", observed=observed)
    if negative:
        result["negative_coverage"] = "Complete local field"
    return result


def link(view="front", **options):
    return dict(dict(view_id=view, match_revision=1, visibility="clear",
                     clue="Synthetic localized reflection", role="support"), **options)


class Proposals(VisualCase):
    def setUp(self):
        super().setUp()
        self.add("lip", "region")
        self.source("film", medium="video")
        self.allow("film", "storage", "automated_analysis")
        self.fixture["motion"] = dict(readings=[])

    def sample(self, key, ms, *, edit="continuous", capture="walk", subject="near",
               phase="approach", end=None, role="walk"):
        options = dict(kind="frame")
        if end is not None:
            options = dict(kind="clip", end_ms=end)
        self.extra(key, data=key.encode(), source="film", capture_id=capture, subject=subject,
                   start_ms=ms, phase=phase, edit=edit, **options)
        if role != "walk":
            self.match(key, 1, role=role)
            self.plan["views"][-1]["match_revision"] = 2
        return self.plan["views"][-1]

    def draft(self, feature, evidence_links, *, inspected=None, entity="lip",
              region="lower_lip", side="central", **options):
        fields = dict(author="synthetic", method="fixture", region=region, side=side,
                      rule_revision=self.versions[feature], evidence=evidence_links)
        fields.update(options)
        answer = beauty.assess(feature, cues(feature) if inspected is None else inspected)
        return obs.record(self.db, EVENT, entity, feature, **fields, **answer)

    def plan_beauty(self, feature, aliases, *, entity="lip", region="lower_lip", side="central",
                    zone="mouth_facial_hair", stage="features", **options):
        self.question(feature, feature, entity, "beauty", region=region, zone=zone, side=side, **options)
        readings = [dict(view=k, visibility="clear", side=side, clue="Synthetic local effect")
                    for k in aliases]
        self.fixture["verification"]["readings"].extend(dict(r, zone=zone) for r in readings)
        self.fixture[stage + "/" + feature] = dict(cues=cues(feature),
                                                   evidence=[dict(r, role="support") for r in readings])
        self.fixture["check/" + feature] = dict(verdict="consistent", reason="Synthetic check")

    def test_still_with_matched_frames_preserves_fill_but_withholds_gloss(self):
        self.plan_beauty(GLOSS, ["v1"])
        self.plan_beauty("beauty_lip_fill", ["v1"])
        state = self.execute()
        final = state["completed"]["verification"]
        self.assertIn("aligned frames", final["routes"][GLOSS]["need"])
        self.assertNotIn(GLOSS, final["checks"])
        item = obs.detail(self.db, EVENT, final["drafts"][GLOSS])
        self.assertEqual((item["stage"], item["status"], item["value"]),
                         ("draft", "indeterminate", None))
        self.assertEqual(item["evidence"][0]["view_id"], "front")
        self.assertEqual(item["run_id"], state["run_id"])
        self.assertEqual(obs.detail(self.db, EVENT, final["drafts"]["beauty_lip_fill"])["status"],
                         "present")
        self.assertFalse(obs.current(self.db, EVENT, stage="adjudication"))

    def test_still_insufficient_for_either_gloss_answer_directly(self):
        for negative in (False, True):
            with self.assertRaisesRegex(ValueError, "aligned frames"):
                self.draft(GLOSS, [link()], inspected=cues(GLOSS, negative))
        unresolved = dict(visibility="clear", observed=["lip_interior"], note="Bright point")
        revision = self.draft(GLOSS, [link()], inspected=unresolved)
        self.assertEqual(obs.detail(self.db, EVENT, revision)["status"], "indeterminate")

    def test_missing_discriminator_needs_no_interval(self):
        for feature, region in (("beauty_hair_motion", "lengths"),
                                ("beauty_ornament_motion", "thumbnail"), (GLOSS, "lower_lip")):
            self.add(region, "region")
            for status, links, options in (
                    ("not_examined", [], {}),
                    ("not_observable", [], dict(missing="No film")),
                    ("indeterminate", [link()], dict(missing="Film", alternatives=["Camera"]))):
                r = obs.record(self.db, EVENT, region, feature, status, region=region, side="left",
                               method="synthetic", author="fixture", reason="Incomplete",
                               qualifier=status, rule_revision=self.versions[feature], evidence=links,
                               **options)
                self.assertEqual(obs.detail(self.db, EVENT, r)["status"], status)

    def test_aligned_frames_need_distinct_clear_same_track_support(self):
        self.sample("one", 100)
        self.sample("same", 100)
        self.sample("two", 120)
        self.sample("person", 150, subject="far")
        self.sample("elsewhere", 150, capture="other")
        self.sample("edited", 150, edit="cut")
        self.sample("repeat", 150, role="replay")
        for other in (link("same"), link("person"), link("elsewhere"), link("edited"),
                      link("repeat", match_revision=2), link("two", role="context"),
                      link("two", visibility="partial", limitation="Hidden")):
            with self.subTest(other=other), self.assertRaisesRegex(ValueError, "aligned frames"):
                self.draft(GLOSS, [link("one"), other])
        self.plan_beauty(GLOSS, ["v2", "v4"])
        state = self.execute()
        row = obs.detail(self.db, EVENT, state["completed"]["verification"]["drafts"][GLOSS])
        self.assertEqual(row["status"], "present")
        self.assertEqual([e["view_id"] for e in row["evidence"]], ["one", "two"])
        self.match("two", 1)
        self.assertFalse(obs.detail(self.db, EVENT, row["revision_id"])["current"])
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.draft(GLOSS, [link("one"), link("two")], previous=row["revision_id"])

    def test_matched_turn_requires_the_supported_track_to_include_a_turn(self):
        self.sample("approach", 0, end=300)
        self.sample("turn", 400, end=500, phase="turn")
        feature = "beauty_sheen"
        self.add("cheek", "region")
        options = dict(entity="cheek", region="cheek", side="left")
        self.plan_beauty(feature, ["v2"], zone="complexion_eyes", **options)
        state = self.execute()
        result = state["completed"]["verification"]
        self.assertIn("registered turn", result["routes"][feature]["need"])
        for links in ([link()], [link("approach"), link("turn", role="context")]):
            with self.assertRaisesRegex(ValueError, "turn"):
                self.draft(feature, links, **options)
        rev = self.draft(feature, [link("turn")], previous=result["drafts"][feature], **options)
        self.assertEqual(obs.detail(self.db, EVENT, rev)["status"], "present")

    def test_turn_frames_and_clip_can_resolve_their_own_questions(self):
        self.sample("one", 130, phase="turn")
        self.sample("two", 150, phase="turn")
        self.sample("clip", 160, end=180)
        self.add("hair", "region")
        self.plan_beauty("beauty_hair_band", ["v2", "v3"], entity="hair", region="lengths",
                         zone="regional_hair")
        rev = self.draft(GLOSS, [link("clip")], inspected=cues(GLOSS, True))
        self.assertEqual(obs.detail(self.db, EVENT, rev)["status"], "absent")
        self.execute()
        self.assertEqual(obs.current(self.db, EVENT, feature_id="beauty_hair_band")[0]["status"],
                         "present")

    def test_context_does_not_supply_a_second_frame_in_the_runner(self):
        self.sample("one", 0)
        self.sample("two", 10)
        self.plan_beauty(GLOSS, ["v2", "v3"])
        self.fixture["features/" + GLOSS]["evidence"][1]["role"] = "context"
        self.assertIn(GLOSS, self.execute()["completed"]["verification"]["routes"])

    def test_reconfiguration_needs_transition_and_two_endpoints(self):
        self.add("hair", "region")
        self.add("collar", "component")
        f = "beauty_reconfiguration"
        obs.add_relationship(self.db, EVENT, "pair", f, ["hair", "collar"])
        scope = dict(entity="pair", region="neckline")
        for ms in (10, 20, 30):
            self.sample(str(ms), ms)
        with self.assertRaisesRegex(ValueError, "3 distinct"):
            self.draft(f, [link("10"), link("30")], **scope)
        rev = self.draft(f, [link("10"), link("20"), link("30")], **scope)
        self.assertEqual(obs.detail(self.db, EVENT, rev)["status"], "present")

    def test_omitting_the_cut_cannot_join_its_endpoints(self):
        self.sample("before", 100)
        self.sample("cut", 110, edit="cut")
        self.plan["views"].pop()
        self.sample("after", 120)
        self.plan_beauty(GLOSS, ["v2", "v3"])
        result = self.execute()["completed"]
        self.assertFalse(result["motion"]["tracks"])
        self.assertIn(GLOSS, result["verification"]["routes"])
        with self.assertRaisesRegex(ValueError, "aligned frames"):
            self.draft(GLOSS, [link("before"), link("after")],
                       previous=result["verification"]["drafts"][GLOSS])
        self.sample("later", 130)
        revision = self.draft(GLOSS, [link("after"), link("later")],
                              previous=result["verification"]["drafts"][GLOSS])
        self.assertEqual(obs.detail(self.db, EVENT, revision)["status"], "present")

    def test_rear_view_cue_cannot_override_a_registered_front(self):
        self.add("hair", "region")
        with self.assertRaisesRegex(ValueError, "back view"):
            self.draft("beauty_hair_below_shoulder", [link()], entity="hair", region="lengths")

    def test_matched_reference_cannot_be_a_crop_of_the_same_still(self):
        self.allow("gallery", "derivatives")
        self.extra("crop", subject="foreground", kind="crop", parent_id="still")
        self.extra("other", data=b"separate reference")
        self.add("forehead", "region")
        scope = dict(region="forehead", entity="forehead")
        with self.assertRaisesRegex(ValueError, "matched reference"):
            self.draft("beauty_concealment", [link(), link("crop")], **scope)
        draft = self.draft("beauty_concealment", [link(), link("other")], **scope)
        self.assertEqual(obs.detail(self.db, EVENT, draft)["status"], "present")

    def test_asymmetry_requires_both_sides_even_for_presence(self):
        key = "styling_asymmetry"
        self.add("other", "component")
        obs.add_relationship(self.db, EVENT, "pair", key, ["shoe", "other"])
        options = dict(author="fixture", method="synthetic", reason="Compared positions",
                       side="both", region="ankle", qualifier="position", rule_revision=self.versions[key])
        with self.assertRaisesRegex(ValueError, "both sides"):
            obs.record(self.db, EVENT, "pair", key, "present", evidence=[link(side="left")], **options)
        revision = obs.record(self.db, EVENT, "pair", key, "present",
                              evidence=[link(side="left"), link(side="right")], **options)
        self.assertEqual(obs.detail(self.db, EVENT, revision)["side"], "both")

    def test_geometry_and_styling_do_not_use_a_still_for_motion(self):
        for feature, value in (("geometry_movement", "displacement"),
                               ("geometry_use", "adjustment"), ("styling_action", "tying")):
            with self.subTest(feature=feature), self.assertRaisesRegex(ValueError, "continuous"):
                obs.record(self.db, EVENT, "shoe", feature, "present", author="fixture",
                           region="strap", rule_revision=self.versions[feature], value=value,
                           method="synthetic", reason="Alleged action", evidence=[link()])

    def test_two_instants_can_keep_displacement_but_not_return_or_recurrence(self):
        self.sample("before", 100)
        self.sample("after", 110)
        self.question("edge", "geometry_movement", "shoe", "geometry")
        signs = ["same_edge", "continuous", "local_reference", "viewpoint_checked",
                 "shifts", "returns", "comparable_cycles", "repeated"]
        views = [dict(side="left", view=v, visibility="clear", clue="Synthetic edge position")
                 for v in ("v2", "v3")]
        self.fixture["motion/edge"] = dict(cues=dict(visibility="clear", signs=signs),
                                           evidence=[dict(v, role="support") for v in views])
        self.fixture["verification"]["readings"].extend(dict(v, zone="ankles_feet") for v in views)
        self.fixture["check/edge"] = dict(verdict="consistent", reason="Local shift only")
        result = self.execute()["completed"]
        raw = result["motion"]["questions"]["edge"]["response"]
        self.assertEqual(raw["cues"]["signs"], signs)
        draft = obs.detail(self.db, EVENT, result["verification"]["drafts"]["edge"])
        self.assertEqual(draft["value"], "displacement")
        self.assertIn("aligned frames", draft["missing"])

    def test_reversed_extra_or_unlocalized_beauty_participants_rejected(self):
        self.add("collar", "component")
        self.add("hair", "region")
        key = "beauty_overlap"
        for name, pair in (("wrong", ["collar", "hair"]), ("third", ["hair", "collar", "shoe"]),
                           ("whole", ["hair", "wearer"])):
            obs.add_relationship(self.db, EVENT, name, key, pair)
            with self.subTest(pair=pair), self.assertRaisesRegex(ValueError, "participant|region"):
                self.draft(key, [link()], entity=name, region="neckline")
            self.plan_beauty(key, ["v1"], entity=name, region="neckline", zone="neck_shoulders",
                             stage="relationships")
            with self.assertRaisesRegex(ValueError, "participant|region"):
                visual.start(self.db, self.plan, visual.FixtureAdapter(self.fixture))
            self.plan["questions"].pop()
        self.assertFalse(obs.history(self.db, EVENT))

    def test_projection_and_direction_are_pinned_in_both_paths(self):
        self.add("collar", "component")
        self.add("hair", "region")
        self.extra("profile")
        key = "beauty_overlap"
        obs.add_relationship(self.db, EVENT, "pair", key, ["hair", "collar"])
        scope = dict(entity="pair", region="neckline", qualifier="front")
        for links in ([link(), link("profile")], [link("profile")]):
            with self.assertRaisesRegex(ValueError, "projection"):
                self.draft(key, links, **scope)
        self.plan_beauty(key, ["v1", "v2"], zone="neck_shoulders", stage="relationships", **scope)
        with self.assertRaisesRegex(ValueError, "projection"):
            self.execute()
        self.fixture["relationships/" + key]["evidence"].pop()
        draft = self.execute()["completed"]["verification"]["drafts"][key]
        item = obs.detail(self.db, EVENT, draft)
        self.assertEqual([p["entity_id"] for p in item["participants"]], ["hair", "collar"])
        self.assertEqual(item["status"], "present")

    def test_wrong_side_state_and_challenge_fail_before_recording(self):
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), states=[
            dict(appearance_id="a", state_id="turn", description="turn")]))
        self.extra("turned", state_id="turn")
        for links in ([link("turned")], [link(), link("turned")],
                      [link(side="left")], [link(side="both")], [link(), link("turned", role="challenge")]):
            with self.assertRaises(ValueError):
                self.draft("beauty_lip_fill", links)
        with self.assertRaisesRegex(ValueError, "contradictory"):
            self.draft("beauty_lip_fill", [link(), link(role="challenge", clue="Counterevidence")])
        with self.assertRaisesRegex(ValueError, "side"):
            self.draft("beauty_brow_arc", [link()], region="brow")
        rev = self.draft("beauty_lip_fill", [link("turned")], state_id="turn")
        self.assertEqual(obs.detail(self.db, EVENT, rev)["state_id"], "turn")

    def test_heel_variant_and_side_cannot_be_substituted(self):
        key = "garments_heel_shape"
        self.question("heel", key, "shoe", "garments", qualifier="stiletto", region="heel")
        support = dict(view="v1", visibility="clear", side="left", role="support", clue="Broad support")
        self.fixture["features/heel"] = dict(evidence=[support], cues=dict(
            target="block", visibility="clear", observed=["profile", "full_support_contour", "broad"]))
        with self.assertRaisesRegex(ValueError, "qualifier|contradict"):
            self.execute()
        for side, value in (("left", "block"), ("both", "stiletto"), ("unspecified", "stiletto")):
            with self.assertRaises(ValueError):
                obs.record(self.db, EVENT, "shoe", key, "present", author="fixture", method="synthetic",
                           reason="Synthetic shape", side=side, qualifier="stiletto", value=value,
                           region="heel", rule_revision=self.versions[key], evidence=[link()])
        self.assertFalse(obs.history(self.db, EVENT))
        self.plan["questions"][-1]["qualifier"] = "block"
        self.fixture["check/heel"] = dict(verdict="consistent", reason="Synthetic profile")
        self.execute()
        self.assertEqual(obs.current(self.db, EVENT, feature_id=key)[0]["value"], "block")


class Inputs(VisualCase):
    def test_blind_resolution_rechecks_ancestor_use(self):
        self.source("cropper")
        self.allow("cropper", "storage", "evaluation")
        self.allow("gallery", "derivatives", "evaluation")
        self.extra("crop", source="cropper", kind="crop", subject="foreground", parent_id="still")
        obs.blind_packet(self.db, EVENT, "a", reviewer="fixture-reader")
        self.assertEqual(len(obs.packet_key(self.db, EVENT, "a", reviewer="fixture-reader")), 2)
        self.allow("gallery", "derivatives", decision="denied")
        with self.assertRaisesRegex(PermissionError, "derivatives"):
            obs.packet_key(self.db, EVENT, "a", reviewer="fixture-reader")

    def test_non_cited_context_is_distinct_from_a_changed_citation(self):
        self.extra("profile")
        self.extra("withheld", data=b"other", usable=False)
        initial = self.execute()
        run = initial["run_id"]
        final = initial["completed"]["verification"]
        self.assertEqual(final["input_views"], {"left": ["v1", "v2"]})
        self.assertEqual(initial["requires_reinspection"], {"left": False})
        self.match("withheld", 1)
        self.assertFalse(visual.status(self.db, run)["requires_reinspection"]["left"])
        self.match("profile", 1)
        updated = visual.status(self.db, run)
        self.assertEqual(updated["input_changes"]["left"], dict(cited=[], context=[
            dict(view_id="profile", match_revision=1, current_match_revision=2)]))
        self.assertTrue(updated["current_drafts"]["left"])
        self.assertTrue(updated["requires_reinspection"]["left"])
        draft = obs.detail(self.db, EVENT, final["drafts"]["left"])
        self.assertEqual([e["view_id"] for e in draft["evidence"]], ["front"])
        self.match("front", 1, "disputed")
        changed = visual.status(self.db, run)
        self.assertFalse(changed["current_drafts"]["left"])
        self.assertEqual(changed["input_changes"]["left"]["cited"], [
            dict(view_id="front", match_revision=1, current_match_revision=None)])
        self.assertEqual(initial["completed"], changed["completed"])

    def test_read_rechecks_authorization_even_with_an_earlier_binding(self):
        binding = media.view_binding(self.db, EVENT, "a", None, "front", 1)
        self.allow("gallery", "automated_analysis", decision="denied")
        with patch.object(media, "local_file") as read:
            with self.assertRaises(PermissionError):
                media.read_media(binding, None, db=self.db)
            self.allow("gallery", "automated_analysis")
            with self.assertRaisesRegex(ValueError, "permission"):
                media.read_media(binding, None, db=self.db)
            self.match("front", 1)
            with self.assertRaisesRegex(ValueError, "Stale"):
                media.read_media(binding, None, db=self.db)
            read.assert_not_called()
