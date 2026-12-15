"""Synthetic Phase 3 round trips using only an in-memory work database."""

import sqlite3
import unittest

from runway_core import evidence, garments, observations as obs
from runway_core.db import migrate
from runway_core.observations.definitions import DEFINITIONS
from tests.test_phase3_observations import fixture, link


class GarmentStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        self.rules = obs.install_rules(self.db)
        fixture(self.db)
        for key in ("shoe", "bag"):
            obs.add_entity(self.db, "E", "a", key, "physical_item", key, subject_id="A")

    def tearDown(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def write(self, key, cues, links, *, entity="shoe", **kwargs):
        if key not in self.rules:
            self.rules[key] = obs.define_rule(self.db, key, garments.FEATURES[key],
                                              author="fixture", reason="Synthetic inspection")
        params = dict(author="proposal", origin="software", method="synthetic-cues-v1",
                      rule_revision=self.rules[key], region="toe", side="left",
                      state_id="approach", stage="draft", evidence=links)
        params.update(kwargs)
        revision = obs.record(self.db, "E", entity, key, **params, **garments.assess(key, cues))
        return obs.detail(self.db, "E", revision)

    def test_separate_sides_closed_split_and_peep_drafts(self):
        closed = dict(visibility="clear", front="closed", edge_traced=True, enclosure_inspected=True,
                      compartments="big_toe", boundaries_traced=True, at_edge="transparent_upper")
        left = [link(clue="Closed transparent front with separate big toe", side="left")]
        negative = self.write("toe_exposure", closed, left)
        split = self.write("toe_division", closed, left)
        peep = self.write("toe_exposure", dict(visibility="clear", front="peep",
                          edge_traced=True, at_edge="skin"),
                          [link("side", "Small aperture against skin", side="right")], side="right")
        self.assertEqual([negative["status"], split["status"], peep["status"]],
                         ["absent", "present", "present"])
        self.assertIn("transparent", negative["negative_coverage"])
        self.assertEqual(peep["value"], "Peep aperture")
        self.assertEqual(split["subject_id"], "A")
        self.assertEqual(peep["evidence"][0]["match_revision"], 1)
        self.assertEqual(peep["rule"]["rule_revision"], self.rules["toe_exposure"])
        self.assertEqual({r["side"] for r in obs.current(self.db, "E", feature_id="toe_exposure")},
                         {"left", "right"})
        self.assertFalse(obs.current(self.db, "E", stage="adjudication"))
        evidence.review(self.db, "E", "front", "disputed", "a", reviewer="fixture",
                        basis="Recheck synthetic match", expected_revision=1)
        self.assertEqual([r["revision_id"] for r in obs.current(self.db, "E")], [peep["revision_id"]])
        self.assertFalse(obs.detail(self.db, "E", negative["revision_id"])["current"])

    def test_unobserved_unexamined_and_ambiguous_sides(self):
        hidden = self.write("toe_exposure", dict(visibility="occluded", limitation="Hem covers toe"),
                            [link(clue="Hem", visibility="occluded", limitation="Toe hidden")])
        skipped = self.write("toe_exposure", {}, [], side="right")
        partial = self.write("toe_division", dict(visibility="partial", mark="notch"),
                             [link("side", "Notch", "partial", limitation="Hidden boundaries")])
        self.assertEqual(hidden["missing"], "Hem covers toe")
        self.assertEqual(skipped["evidence"], [])
        self.assertEqual([r["status"] for r in (hidden, skipped, partial)],
                         ["not_observable", "not_examined", "indeterminate"])
        self.assertTrue(partial["missing"] and partial["alternatives"])

    def test_conflict_needs_multiple_captures_and_matching_state(self):
        cues = dict(visibility="conflicting", alignment_checked=True,
                    readings=["Open edge", "Enclosure"])
        for view in ("crop", "turn"):
            with self.assertRaises(ValueError):
                self.write("toe_exposure", cues, [link(clue="Aperture"),
                           link(view, "Continuous front", role="challenge")])
        result = self.write("toe_exposure", cues, [link(clue="Aperture"),
                            link("side", "Continuous front", role="challenge")])
        self.assertEqual(result["status"], "conflicting")

    def test_mismatched_scope_and_stale_rule_rejected(self):
        cues = dict(visibility="clear", front="open", edge_traced=True, at_edge="skin")
        for links in ([], [link(side="right")], [link("second")], [link("turn")],
                      [dict(link(), match_revision=88)], [link(visibility="partial", limitation="crop")]):
            with self.assertRaises(ValueError):
                self.write("toe_exposure", cues, links)
        obs.define_rule(self.db, "toe_exposure", DEFINITIONS["toe_exposure"], author="fixture",
                        reason="Another revision", previous=self.rules["toe_exposure"])
        with self.assertRaisesRegex(ValueError, "rule revision"):
            self.write("toe_exposure", cues, [link(clue="Exposed front")])

    def test_position_and_support_change_independently(self):
        position = dict(visibility="clear", placement="underarm", body_located=True)
        args = dict(entity="bag", region="carry", side="unspecified")
        links = [link(clue="Under the arm, route obscured")]
        location = self.write("garments_bag_placement", position, links, **args)
        support = self.write("bag_support", position, links, **args)
        turn = self.write("bag_support", dict(position, anchors_traced=True, route="to_shoulder",
                          load="suspended_in_motion"), [link("turn", "Suspension to shoulder")],
                          state_id="turn", **args)
        self.assertEqual((location["value"], support["status"], turn["status"]),
                         ("underarm", "indeterminate", "present"))

    def test_hybrid_and_unresolved_forms_have_distinct_owner_paths(self):
        for entity, kind, parent in (("skort", "physical_item", None), ("panel", "component", "skort"),
                                     ("flare", "visible_form", "panel"), ("legs", "visible_form", "skort"),
                                     ("extra", "visible_form", None)):
            obs.add_entity(self.db, "E", "a", entity, kind, entity, subject_id="A", parent_id=parent)
        scope = dict(region="lower", side="unspecified")
        self.write("garments_independence", dict(visibility="clear", kind="garment", junction="separate",
                   own_structure=True, entire_boundary=True), [link(clue="Complete external boundary")],
                   entity="skort", **scope)
        self.write("garments_identity", dict(visibility="clear", form="skort", whole_object_traced=True,
                   observed=["shorts_body", "skirt_panel", "integrated_join"]),
                   [link(clue="Integrated panel and shorts")], entity="skort", **scope)
        self.write("garments_independence", dict(visibility="clear", junction="fixed", entire_boundary=True),
                   [link(clue="Panel permanently joined")], entity="panel", **scope)
        self.write("garments_independence", dict(visibility="clear", junction="hidden"),
                   [link(clue="Band hides join")], entity="extra", **scope)
        for entity, form, observed in (("flare", "skirt", ["one_lower_opening", "skirt_body"]),
                                       ("legs", "shorts", ["two_leg_openings", "short_legs"]),
                                       ("extra", "belt", ["waist_band", "fastening_traced"])):
            self.write("form_presence", dict(visibility="clear", form=form, observed=observed),
                       [link(clue="Synthetic form " + form)], entity=entity, qualifier=form, **scope)
        before = self.db.total_changes
        result = garments.object_map(self.db, "E", "A", state_id="approach")
        self.assertEqual(before, self.db.total_changes)
        self.assertEqual(result["stage"], "draft")
        self.assertEqual(set(result["proposed_owner_groups"]), {"skort"})
        self.assertEqual(set(result["proposed_owner_groups"]["skort"]), {"skort", "panel", "flare", "legs"})
        self.assertEqual(result["entries"]["flare"]["parent_id"], "panel")
        self.assertEqual(result["entries"]["flare"]["physical_anchor"], "skort")
        self.assertEqual(result["unresolved_owner"], ["extra"])
        self.assertEqual(garments.object_map(self.db, "E", "A", state_id="turn")["entries"], {})
        with self.assertRaises(ValueError):
            garments.object_map(self.db, "E", "A", state_id="unknown")

    def test_assembly_keeps_participant_ids_and_does_not_create_owners(self):
        obs.add_entity(self.db, "E", "a", "pouch", "visible_form", "inner body", subject_id="A")
        key = "garments_assembly"
        self.rules[key] = obs.define_rule(self.db, key, garments.FEATURES[key],
                                         author="fixture", reason="Test relational inspection")
        obs.add_relationship(self.db, "E", "bundle", key, ["bag", "pouch"])
        answer = self.write(key, dict(visibility="clear", target="connected",
                            observed=["distinct_bodies", "shared_grip"]), [link(clue="Two forms in hand")],
                            region="grip", side="unspecified", entity="bundle", qualifier="connected")
        self.assertEqual(answer["status"], "indeterminate")
        result = garments.object_map(self.db, "E", "A", state_id="approach")
        self.assertEqual(result["entries"]["bundle"]["participants"], ["bag", "pouch"])
        self.assertEqual(result["proposed_owner_groups"], {})

    def test_claim_is_entity_and_revision_scoped(self):
        def cite(statement, **kwargs):
            return obs.add_claim(self.db, "E", "synthetic-report", source_id="notes", locator="urn:fixture",
                                 statement=statement, scope="entity", author="source mapper", reason="Synthetic",
                                 appearance_id="a", entity_id="bag", region="body", **kwargs)
        claim = cite("The bag is a frame purse.")
        data = dict(visibility="clear", basis="claim", form="frame purse", source_scope="entity",
                    exact_match=True, assertion="names")
        scope = dict(basis="claim", qualifier="frame purse", region="body", side="unspecified", claims=[claim])
        with self.assertRaises(ValueError):
            self.write("form_presence", data, [], entity="shoe", **scope)
        result = self.write("form_presence", data, [], entity="bag", **scope)
        self.assertEqual(result["inputs"], [claim])
        self.assertEqual(result["value"], "frame purse")
        self.assertFalse(obs.current(self.db, "E"))
        self.assertEqual(len(obs.current(self.db, "E", basis="claim")), 1)
        cite("Neither subject nor variant verified.", previous=claim)
        self.assertFalse(obs.current(self.db, "E", basis="claim"))

    def test_detail_and_quality_checks_keep_review_open(self):
        data = dict(visibility="clear", front="peep", edge_traced=True, at_edge="skin")
        links = [link(clue="Toe opening"), link("crop", "Enlarged opening"), link("side", "Toe edge")]
        draft = self.write("toe_exposure", data, links)
        checks = garments.review_checks(self.db, "E", draft["revision_id"], usable=True)
        self.assertEqual(checks["distinct_captures"], 2)
        self.assertEqual(len(checks["view_pins"]), 3)
        self.assertTrue(checks["examined"] and checks["resolved"])
        self.assertIsNone(checks["agreement"])
        self.assertIsNone(checks["exact_value_match"])
        with self.assertRaises(ValueError):
            garments.review_checks(self.db, "E", draft["revision_id"], usable=True, reference=draft["revision_id"])
        missed = self.write("toe_exposure", {}, [], side="right")
        self.assertFalse(garments.review_checks(self.db, "E", missed["revision_id"], usable=True)["examined"])

    def test_available_detail_is_not_diagnostic_coverage(self):
        packet = evidence.synthetic_case("F", extended=True)
        evidence.intake(self.db, packet)
        evidence.review(self.db, "F", "front", "matched", "a", expected_revision=0,
                        reviewer="fixture", basis="Matching collar and braid")
        evidence.review(self.db, "F", "cuff", "candidate", "a", expected_revision=0,
                        reviewer="fixture", basis="Braid requires corroboration")
        obs.add_entity(self.db, "F", "a", "wearer", "subject", "wearer")
        obs.add_entity(self.db, "F", "a", "shoe", "visible_form", "shoe", subject_id="wearer")
        revision = obs.record(self.db, "F", "shoe", "toe_exposure", rule_revision=self.rules["toe_exposure"],
                              author="fixture", origin="software", method="synthetic", region="toe",
                              side="left", evidence=[link(clue="Hem", visibility="occluded",
                                                         limitation="Toe hidden")],
                              **garments.assess("toe_exposure", dict(visibility="occluded")))
        checks = garments.review_checks(self.db, "F", revision, usable=False)
        self.assertFalse(checks["detail_available"])
        self.assertIn("cuff", [v["view_id"] for v in checks["withheld_views"]])
        evidence.review(self.db, "F", "cuff", "matched", "a", expected_revision=1,
                        reviewer="fixture", basis="Synthetic collar correspondence")
        checks = garments.review_checks(self.db, "F", revision, usable=False)
        self.assertTrue(checks["detail_available"])
        detail, = [v for v in checks["available_views"] if v["kind"] == "detail"]
        self.assertEqual((detail["source_id"], detail["position"], detail["match_revision"]),
                         ("details", "002", 2))
        self.assertFalse(detail["cited"] or checks["usable"] or checks["resolved"])
        self.assertEqual(checks["distinct_captures"], 1)

    def test_current_side_readings_reject_different_states(self):
        args = dict(entity="A", region="ear", qualifier="ear ornament")
        visible = dict(visibility="clear", bounded_object=True, located_on_side=True)
        bare = dict(visibility="clear", whole_region_checked=True, bare=True)
        left = self.write("garments_side_presence", visible, [link(clue="Bounded ornament")], **args)
        right = self.write("garments_side_presence", bare, [link(clue="Entire ear bare")],
                           side="right", **args)
        result = garments.compare_sides(dict(left=left, right=right), orientation="wearer")
        self.assertEqual(result["pattern"], "one-sided")
        turn = self.write("garments_side_presence", bare, [link("turn", "Ear bare")],
                          side="right", state_id="turn", **args)
        with self.assertRaises(ValueError):
            garments.compare_sides(dict(left=left, right=turn), orientation="wearer")
        with self.assertRaises(ValueError):
            garments.compare_sides(dict(left=right, right=left), orientation="wearer")
