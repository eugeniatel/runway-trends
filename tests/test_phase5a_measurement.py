"""Disposable D20/D38/D44 database fixtures. No inventory, images or real reviewers."""

import sqlite3
import unittest

from runway_core import db, evidence, measurement as m, observations as obs

META = dict(author="fixture", reason="Synthetic test only")


def target(look, side="left", eligibility="eligible", **kw):
    return dict(dict(target_id=look + "-" + side, appearance_id=look, region="toe", side=side,
                     feature="toe_exposure", unit="footwear side", eligibility=eligibility,
                     basis="Synthetic roster", requirement="trace boundary"), **kw)


class Fixture(unittest.TestCase):
    def setUp(self):
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        db.migrate(self.c)
        self.rules = obs.install_rules(self.c)
        self.register(["a", "b"])

    def tearDown(self):
        self.assertEqual(self.c.execute("PRAGMA foreign_key_check").fetchall(), [])

    def register(self, ids):
        packet = dict(event=dict(event_id="E", scope="synthetic only"),
                      sources=[dict(source_id="studio", medium="photo", locator="urn:example")],
                      appearances=[], slots=[])
        for look in ids:
            packet["appearances"].append(dict(appearance_id=look, walk_id="walk-" + look,
                                               basis="Synthetic appearance"))
            packet["slots"].append(dict(slot_id="slot-" + look, source_id="studio", kind="photo",
                                        capture_id="c-" + look, locator="urn:fixture:" + look,
                                        views=[dict(view_id="v-" + look, subject_id="test", usable=True)]))
        evidence.intake(self.c, packet)
        for look in ids:
            self.match(look, "matched", 0)
            obs.add_entity(self.c, "E", look, "subject-" + look, "subject", "synthetic wearer")
            self.entity(look, "shoe-" + look)

    def match(self, look, status, previous, state_id=None):
        return evidence.review(self.c, "E", "v-" + look, status, look, reviewer="align",
                               basis="Synthetic cue", expected_revision=previous, state_id=state_id)

    def entity(self, look, key, kind="physical_item"):
        obs.add_entity(self.c, "E", look, key, kind, "synthetic", subject_id="subject-" + look)

    def intake(self, **records):
        evidence.intake(self.c, dict(event=dict(event_id="E"), **records))

    def targets(self, *items):
        self.intake(targets=list(items))
        return [dict(target_id=t["target_id"], entity_id="shoe-" + t["appearance_id"]) for t in items]

    def sides(self, *looks):
        return [dict(appearance_id=look, entity_id="shoe-" + look, side=side)
                for look in looks for side in ("left", "right")]

    def roster(self, bindings=(), **kwargs):
        feature = kwargs.pop("feature_id", "toe_exposure")
        args = dict(META, feature_id=feature, rule_revision=self.rules[feature],
                    scope="registered synthetic opportunities", level="attribute", bindings=bindings)
        args.update(kwargs)
        return m.freeze_roster(self.c, "E", args.pop("name", "study"), **args)

    def read(self, look="a", status="present", *, side="left", stage="draft",
             entity_id=None, feature_id="toe_exposure", match=1, **kw):
        params = dict(author="model", method="cue-test", origin="machine", reason="synthetic",
                      stage=stage, region="toe", side=side, rule_revision=self.rules[feature_id])
        if stage != "draft":
            params.update(author=stage, origin="human", method="synthetic role")
        author = kw.get("author", params["author"])
        if status in ("absent", "present", "indeterminate"):
            if stage == "blind":
                token = obs.blind_packet(self.c, "E", look, reviewer=author)[0]["token"]
                source = dict(token=token)
            else:
                source = dict(view_id="v-" + look, match_revision=match)
            params.update(evidence=[dict(source, visibility="clear", clue="Synthetic toe boundary")])
        if status == "absent":
            params.update(negative_coverage="Complete synthetic enclosure")
        if status == "not_observable":
            params.update(missing="Obscured front")
        if status == "indeterminate":
            params.update(missing="Exposed edge", alternatives=["Closed front", "Opening"])
        params.update(kw)
        return obs.record(self.c, "E", entity_id or "shoe-" + look, feature_id, status, **params)

    def judge(self, look="a", status="present", *, previous=None, prior_review=None,
              origin="human", **kw):
        blind = self.read(look, status, stage="blind", previous=prior_review, **kw)
        return self.read(look, status, stage="adjudication", previous=previous, inputs=[blind],
                         origin=origin, **kw)

    def result(self, roster, **kwargs):
        return m.calculate(self.c, "E", roster, **kwargs)["reports"]["fixed"]

    def detail(self, revision):
        return m.detail(self.c, "E", revision)


class Counts(Fixture):
    def test_one_present_one_obscured_and_trace(self):
        roster = self.roster(self.targets(target("a"), target("b")))
        self.assertEqual(self.result(roster)["counts"]["missing_ids"], ["a-left", "b-left"])
        pin = self.judge()
        self.judge("b", "not_observable")
        evidence.assess(self.c, "E", "a-left", "v-a", visibility="clear", adequate=True,
                        cue="Synthetic opening", reviewer="fixture-check")
        result = self.result(roster)
        count = result["counts"]
        self.assertEqual((count["minimum"], count["maximum"]), (0.5, 1))
        self.assertEqual((count["resolved_share"], count["coverage"]), (1, 0.5))
        self.assertEqual((count["not_observable"], count["inspection_completion"]), (1, 1))
        self.assertEqual(count["evidence_coverage"], 0.5)
        self.assertEqual(result["members"][0]["revisions"], [pin])
        self.assertEqual(obs.trace(self.c, "E", pin)[-1]["evidence"][0]["match_revision"], 1)

    def test_skip_exclusion_no_input_and_no_estimate(self):
        empty = self.roster()
        zero = self.result(empty)["counts"]
        self.assertEqual(zero["eligible"], 0)
        self.assertTrue(all(zero[k] is None for k in ("minimum", "maximum", "resolved_share",
                            "coverage", "evidence_coverage", "inspection_completion")))
        keys = self.targets(target("a", eligibility="excluded"), target("b"))
        roster = self.roster(keys, previous=empty)
        self.judge("a", "absent")
        self.judge("b", "not_applicable")
        result = self.result(roster)
        self.assertEqual(result["counts"]["not_applicable"], 2)
        self.assertEqual(result["exclusions"], {"roster": 1, "adjudication": 1})
        self.assertIsNone(result["counts"]["minimum"])
        revision = m.measure(self.c, "E", "empty", roster_revision=roster, **META)
        self.assertTrue(self.detail(revision)["current"])

    def test_current_exact_question_only_and_no_automatic_acceptance(self):
        roster = self.roster(self.targets(target("a"), target("b")))
        self.read()
        self.judge(side="right")
        self.judge(region="arch")
        self.judge(qualifier="other")
        self.judge(feature_id="toe_division")
        self.entity("a", "other")
        self.judge(entity_id="other")
        self.judge("b", origin="machine")
        result = self.result(roster)
        self.assertEqual(result["counts"]["not_examined"], 2)
        self.assertEqual(result["gaps"], {"missing": 1, "nonhuman_adjudication": 1})
        self.assertIsNone(result["counts"]["resolved_share"])
        self.assertEqual(result["counts"]["maximum"], 1)
        self.judge(status="not_examined")
        self.assertEqual(self.result(roster)["counts"]["missing_ids"], [])

    def test_claim_basis_and_qualifier_never_cross(self):
        self.intake(targets=[target("a", feature="component_material")])
        self.entity("a", "fabric", "component")
        keys = [dict(target_id="a-left", entity_id="fabric")]
        args = dict(feature_id="component_material", basis="claim")
        with self.assertRaises(ValueError):
            self.roster(keys, **args)
        r = self.roster(keys, qualifier="silk", **args)
        claim = obs.add_claim(self.c, "E", "synthetic", scope="entity", source_id="studio",
                              locator="urn:claim", statement="Synthetic component material",
                              entity_id="fabric", appearance_id="a", **META)
        for qualifier in ("wool", "silk"):
            kwargs = dict(entity_id="fabric", evidence=[], claims=[claim], qualifier=qualifier, **args)
            assisted = self.read(stage="assisted", unproposed=True, **kwargs)
            self.read(stage="adjudication", inputs=[assisted], **kwargs)
            self.assertEqual(self.result(r)["counts"]["present"], int(qualifier == "silk"))
            self.assertIsNone(self.result(r)["counts"]["evidence_coverage"])

    def test_disputed_joint_assignments(self):
        r = self.roster(self.targets(*(target(k, eligibility="unknown") for k in ("a", "b"))))
        self.judge()
        for bad in (None, {}, {"bad": {"a-left": False}}, {"bad": {"a-left": 1, "b-left": True}},
                    {"bad": {"a-left": True, "b-left": True, "other": False}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                m.calculate(self.c, "E", r, scenarios=bad)
        scenarios = {"both": {"a-left": True, "b-left": True},
                     "only_a": {"a-left": True, "b-left": False},
                     "neither": {"a-left": False, "b-left": False}}
        reports = m.calculate(self.c, "E", r, scenarios=scenarios)["reports"]
        self.assertEqual(reports["both"]["counts"]["minimum"], 0.5)
        self.assertEqual(reports["only_a"]["counts"]["minimum"], 1)
        self.assertIsNone(reports["neither"]["counts"]["maximum"])
        self.assertEqual(reports["neither"]["exclusions"], {"scenario": 2})

    def test_wrong_mapping_duplicate_and_unknown_rejected(self):
        keys = self.targets(target("a"))
        for invalid in (keys * 2, [dict(keys[0], side="right")], [dict(keys[0], entity_id="shoe-b")],
                        [dict(keys[0], state_id="unknown")], [dict(keys[0], target_id="foreign")],
                        [dict(keys[0], region="sole")], [dict(keys[0], status="present")]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.roster(invalid)
        self.intake(targets=[target("a", target_id="duplicate", unit="second identification")])
        with self.assertRaisesRegex(ValueError, "Duplicate opportunity"):
            self.roster(keys, unit="appearance")

    def test_relationship_participants_and_inverse(self):
        self.entity("a", "band")
        obs.add_relationship(self.c, "E", "out", "layering", ["band", "shoe-a"])
        obs.add_relationship(self.c, "E", "in", "layering", ["shoe-a", "band"])
        self.intake(targets=[target("a", target_id=k, unit=k, feature="layering") for k in ("out", "in")])
        keys = [dict(target_id=k, entity_id=k) for k in ("out", "in")]
        with self.assertRaisesRegex(ValueError, "inverse"):
            self.roster(keys, feature_id="layering")
        r = self.roster(keys[:1], feature_id="layering")
        self.assertEqual(self.detail(r)["payload"]["slots"][1]["participants"], ["band", "shoe-a"])

    def test_toe_rollup_one_opportunity_per_side(self):
        r = self.roster(self.sides("a", "b"), unit="appearance")
        self.judge("a", "absent")
        self.judge("b", "present")
        self.judge("b", "absent", side="right")
        counts = self.result(r)["counts"]
        self.assertEqual((counts["present"], counts["absent"], counts["not_examined"]), (1, 0, 1))
        self.judge("a", "absent", side="right")
        counts = self.result(r)["counts"]
        self.assertEqual((counts["present"], counts["absent"], counts["eligible"]), (1, 1, 2))

    def test_toe_missing_looks_different_shoes_and_duplicates(self):
        self.entity("a", "right-shoe")
        keys = self.sides("a")
        keys[1]["entity_id"] = "right-shoe"
        with self.assertRaises(ValueError):
            self.roster(keys + keys, unit="appearance")
        r = self.roster(keys, unit="appearance")
        self.judge("a")
        self.judge("a", side="right", entity_id="right-shoe")
        self.judge("b")
        result = self.result(r)
        self.assertEqual(result["counts"]["present"], 1)
        self.assertEqual(result["counts"]["missing_ids"], ["b"])
        self.assertEqual(len(result["members"][0]["revisions"]), 2)

    def test_toe_compatible_configuration_required(self):
        self.intake(states=[dict(appearance_id="a", state_id="turn", description="turn")])
        keys = self.sides("a")
        keys[1]["state_id"] = "turn"
        with self.assertRaisesRegex(ValueError, "configurations"):
            self.roster(keys, unit="appearance")
        self.match("a", "matched", 1, "turn")
        keys[0]["state_id"] = "turn"
        r = self.roster(keys, unit="appearance")
        self.judge(status="absent", match=2, state_id="turn")
        self.judge(status="absent", match=2, side="right")
        self.assertEqual(self.result(r)["counts"]["absent"], 0)

    def test_wrong_state_assessment_cannot_inflate_coverage(self):
        self.intake(states=[dict(appearance_id="a", state_id="turn", description="turn")])
        keys = self.targets(target("a"))
        keys[0]["state_id"] = "turn"
        r = self.roster(keys)
        evidence.assess(self.c, "E", "a-left", "v-a", visibility="clear", adequate=True,
                        reviewer="test", cue="Synthetic unassigned state")
        self.assertEqual(self.result(r)["counts"]["evidence_coverage"], 0)

    def test_closed_but_different_underlying_states_not_combined(self):
        self.intake(states=[dict(appearance_id="a", state_id=s, description=s) for s in ("turn", "walk")],
                    slots=[dict(slot_id="turn", source_id="studio", kind="photo", locator="urn:turn",
                                views=[dict(view_id="turn", subject_id="test", usable=True)])])
        self.match("a", "matched", 1, "walk")
        evidence.review(self.c, "E", "turn", "matched", "a", reviewer="align",
                        state_id="turn", basis="Synthetic", expected_revision=0)
        r = self.roster(self.sides("a"), unit="appearance")
        for side, view, rev in [("left", "v-a", 2), ("right", "turn", 1)]:
            draft = self.read(status="absent", side=side,
                              evidence=[dict(view_id=view, match_revision=rev,
                                             visibility="clear", clue="Edge")])
            args = dict(status="absent", side=side,
                        evidence=[dict(view_id=view, match_revision=rev, visibility="clear", clue="Edge")])
            assisted = self.read(stage="assisted", inputs=[draft], **args)
            self.read(stage="adjudication", inputs=[assisted], **args)
        report = self.result(r)
        self.assertEqual(report["side_opportunity_status"], {"absent": 2, "not_examined": 2})
        self.assertEqual(report["counts"]["indeterminate"], 1)
        self.assertEqual(report["counts"]["absent"], 0)

    def test_conflicting_captures_and_skipped_slots_stay_unresolved(self):
        self.intake(slots=[dict(slot_id="other", source_id="studio", kind="photo", locator="urn:other",
                                views=[dict(view_id="other", subject_id="test", usable=True)])])
        evidence.review(self.c, "E", "other", "matched", "a", reviewer="align",
                        basis="Synthetic", expected_revision=0)
        r = self.roster(self.targets(target("a"), target("b")))
        links = [dict(view_id=view, match_revision=1, visibility="clear", role=role, clue="Edge")
                 for view, role in (("v-a", "support"), ("other", "challenge"))]
        prior = self.read(status="conflicting", stage="assisted", unproposed=True, evidence=links)
        self.read(status="conflicting", stage="adjudication", inputs=[prior], evidence=links)
        self.judge("b", "not_examined")
        result = self.result(r)["counts"]
        self.assertEqual((result["conflicting"], result["not_examined"]), (1, 1))
        self.assertEqual(result["inspection_completion"], 0.5)
        self.assertEqual(result["coverage"], 0)
        self.assertIsNone(result["resolved_share"])

    def test_d44_aggregate_rehearsal_is_synthetic(self):
        ids = ["a", "b"] + [f"synthetic-{n:02}" for n in range(60)]
        self.register(ids[2:])
        r = self.roster(self.sides(*ids[:-3]), unit="appearance")
        for look in ids[:29]:
            self.judge(look)
        for look in ids[29:52]:
            for side in ("left", "right"):
                self.judge(look, "absent", side=side)
        for look in ids[52:56]:
            self.judge(look, feature_id="toe_division")
            self.judge(look, "indeterminate")
        for look in ids[56:59]:
            self.judge(look, "not_examined")
        counts = self.result(r)["counts"]
        self.assertEqual((counts["present"], counts["absent"], counts["unresolved"]), (29, 23, 10))
        self.assertEqual((counts["indeterminate"], counts["not_examined"]), (4, 6))
        self.assertEqual(counts["missing_ids"], ids[-3:])
        self.assertEqual((counts["minimum"], counts["maximum"]), (29/62, 39/62))
        self.assertEqual((counts["resolved_share"], counts["coverage"]), (29/52, 52/62))
