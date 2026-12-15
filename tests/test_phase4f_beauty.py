"""Synthetic cue and database checks. Nothing here scores a visual detector."""

import json
import sqlite3
import unittest
from copy import deepcopy

from runway_core import beauty as b, evidence, observations as obs
from runway_core.db import migrate
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.registry import _validate
from tests.test_phase3_observations import fixture, link


def positive(feature):
    rule = b.TESTS[feature]
    return dict(visibility="clear", observed=(rule.context + " " + rule.positive).split())


def excluded(feature):
    rule = b.TESTS[feature]
    return dict(visibility="clear", observed=rule.context.split() + [rule.negative],
                negative_coverage="Whole scoped site traced under suitable conditions.")


NAIL = "regional_beauty"
TOES = [b.Unit(NAIL, "toenail", "left", i) for i in range(1, 6)]


class RuleTests(unittest.TestCase):
    def test_shared_contract_and_determinism(self):
        self.assertIs(b.FEATURES[NAIL], DEFINITIONS[NAIL])
        for key, rule in b.FEATURES.items():
            _validate(rule)
            self.assertTrue(key == NAIL or key.startswith("beauty_"))
        for case in b.examples():
            cues = deepcopy(case["cues"])
            answer = b.assess(case["feature_id"], cues)
            self.assertEqual(answer["status"], case["expected_status"])
            self.assertEqual(json.loads(json.dumps(answer)), answer)
            self.assertEqual(cues, case["cues"])
            self.assertEqual(answer, b.assess(case["feature_id"], cues))
            self.assertFalse(answer.keys() - {"status", "value", "reason", "negative_coverage",
                                              "uncertainty", "alternatives", "missing"})

    def test_every_context_and_discriminator_required(self):
        for feature in b.TESTS:
            with self.subTest(feature=feature):
                self.assertEqual(b.assess(feature, {})["status"], "not_examined")
                yes = positive(feature)
                if feature == "beauty_experimental":
                    self.assertEqual(b.assess(feature, yes)["status"], "indeterminate")
                    yes.update(note="Prismatic ridge extends past the lower lid.",
                               descriptors=dict(silhouette="ridge", material_appearance="reflective",
                                                extent="lower lid", joins=None, behavior=None,
                                                composition="interrupts outline"))
                self.assertEqual(b.assess(feature, yes)["status"], "present")
                for i in range(len(yes["observed"])):
                    incomplete = deepcopy(yes)
                    incomplete["observed"].pop(i)
                    self.assertEqual(b.assess(feature, incomplete)["status"], "indeterminate")
                no = excluded(feature)
                self.assertEqual(b.assess(feature, no)["status"], "absent")
                self.assertEqual(b.assess(feature, dict(no, visibility="partial"))["status"],
                                 "indeterminate")
                no.pop("negative_coverage")
                self.assertEqual(b.assess(feature, no)["status"], "indeterminate")

    def test_appearance_does_not_establish_mechanism(self):
        for key, seen, note in [
            ("ponytail", ["convergence"], "Back hidden below the gathering point."),
            ("hair_fastener", ["hair_junction"], "A transverse line is visible."),
            ("concealment", ["same_site"], "Even-looking field."),
            ("sheen", ["field_boundary"], "A single clipped highlight."),
            ("eye_extension", ["lid_state", "graphic_path"], "Outer corner painted over."),
            ("brow_fibers", ["brow_location"], "Low contrast."),
            ("lash_addition", ["lid_state", "row_boundary"], "Long lashes."),
            ("overdraw", ["expression_checked"], "An outline obscures the lip edge."),
            ("facial_fibers", ["facial_region_resolved"], "Shadow at the upper lip."),
            ("nail_ornament", ["nail_boundary"], "Adjacent ring."),
            ("skin_support", ["localized_mark"], "Imagery under an opening."),
            ("continuity", ["same_state"], "Hue is similar across a concealed span."),
            ("restraint", ["owners_traced", "same_state"], "Tips interrupt the collar."),
        ]:
            with self.subTest(key=key):
                result = b.assess("beauty_" + key, dict(visibility="clear", observed=seen, note=note))
                self.assertEqual(result["status"], "indeterminate")
                self.assertIn(note, result["reason"])
                self.assertTrue(result["alternatives"] and result["missing"])
                self.assertNotIn("value", result)

    def test_malformed_input_rejected(self):
        for key, cues in [
            ("unknown", {}), (NAIL, []), (NAIL, {"status": "absent"}),
            (NAIL, {"visibility": "occluded"}), (NAIL, {"visibility": "bright"}),
            (NAIL, dict(visibility="clear", observed="bright_red_field_on_nail")),
            (NAIL, dict(visibility="clear", observed=["nail_boundary"]*2)),
            (NAIL, dict(visibility="clear", observed=["toe_exposure"])),
            (NAIL, dict(visibility="clear", observed=["nail_boundary"], negative_coverage="full")),
            (NAIL, dict(positive(NAIL), visibility="unexamined", limitation="Missing")),
            (NAIL, dict(positive(NAIL), observed=positive(NAIL)["observed"]+
                        ["no_bright_red_on_plate_or_edges"])),
            ("beauty_credit", dict(visibility="clear")),
        ]:
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                b.assess(key, cues)

    def test_d38_states(self):
        cases = [{}, positive(NAIL), excluded(NAIL), dict(visibility="partial"),
                 dict(visibility="occluded", limitation="Closed shoe"),
                 dict(visibility="not_applicable", limitation="Excluded by the stated question"),
                 dict(visibility="conflicting", limitation="Conflicting captures after alignment")]
        self.assertEqual({b.assess(NAIL, c)["status"] for c in cases}, set(obs.STATUSES))

    def test_attribution_questions_are_independent(self):
        for feature, kind in [("beauty_intervention", "intervention"), ("beauty_intent", "intent"),
                              ("beauty_execution", "execution"), ("beauty_credit", "credit"),
                              ("beauty_product", "product")]:
            report = dict(kind=kind, source_id="test", locator="folio 2", scope="appearance",
                          date="2026-12-01", statement=f"Synthetic {kind} assertion.")
            self.assertEqual(b.assess(feature, report)["value"], report["statement"])
            with self.assertRaises(ValueError):
                b.assess(feature, dict(report, explicit_exclusion="omitted from credits"))
        denial = "The team explicitly ruled out product X on this appearance."
        no = b.assess("beauty_product", dict(report, statement=denial, explicit_exclusion=denial))
        self.assertEqual(no["negative_coverage"], denial)
        self.assertEqual(no["status"], "absent")


class SweepTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        self.rules = obs.install_rules(self.db)
        fixture(self.db)

    def tearDown(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def install(self, *keys):
        for key in keys:
            if key not in self.rules:
                self.rules[key] = obs.define_rule(self.db, key, b.FEATURES[key],
                                                  author="synthetic", reason="Chapter 18 test")

    def sweep(self, inspections, roster=None, **kwargs):
        args = dict(event_id="E", appearance_id="a", subject_id="A", state_id="approach",
                    view_id="front", match_revision=1, inspections=inspections, roster=roster)
        return b.sweep(self.db, **dict(args, **kwargs))

    def test_default_sweep_preserves_absent_proposals_and_failed_localization(self):
        failed = b.Unit("beauty_lash_fibers", "upper_lashes", "right")
        packet = self.sweep({failed: dict(visibility="unexamined", limitation="Tracking failure")},
                            mirrored=True, image_sides={failed: "left"})
        rows = packet["rows"]
        self.assertEqual({r["answer"]["status"] for r in rows}, {"not_examined"})
        self.assertEqual(sum(r["omitted"] for r in rows), len(rows)-1)
        self.assertEqual({b.TESTS[r["feature_id"]].area for r in rows},
                         {"hair", "complexion", "eye", "brow", "lashes", "lips",
                          "facial_hair", "nails", "body"})
        nail_rows = [r for r in rows if r["feature_id"] == NAIL]
        self.assertEqual(len(nail_rows), 20)
        row, = (r for r in rows if not r["omitted"])
        self.assertEqual((row["side"], row["image_side"]), ("right", "left"))
        self.assertFalse(row["inspected"])
        self.assertEqual(packet["view"]["subject_id"], "A")
        self.assertEqual(packet["view"]["capture_subject"], "foreground")
        self.assertEqual(packet["view"]["source_id"], "gallery")
        self.assertEqual(packet, json.loads(json.dumps(packet)))
        with self.assertRaises(ValueError):
            b.coverage(packet, NAIL)
        self.assertIsNone(b.coverage(packet, NAIL, region="toenail")["rates"]["resolved_share"])

    def test_nails_four_negatives_and_one_obscured(self):
        checks = {u: dict(excluded(NAIL), note="Pale plate. Red on adjacent bow.") for u in TOES[:4]}
        checks[TOES[4]] = dict(visibility="occluded", limitation="Strap")
        packet = self.sweep(checks, TOES)
        foot = b.nail_configuration(packet, "toenail", "left")
        self.assertIsNone(foot["any"])
        self.assertIsNone(foot["exactly_one"])
        self.assertEqual(foot["possible_count"], [0, 1])
        self.assertEqual(foot["coverage"]["rates"], dict(minimum=0, maximum=.2, resolution=.8,
                         evidence=.8, inspection=1, resolved_share=0))
        self.assertEqual(foot["coverage"]["counts"]["not_observable"], 1)
        self.assertIsNone(b.coverage(packet, NAIL, disputed=TOES[:1])["rates"])
        checks.pop(TOES[4])
        checks[TOES[0]] = positive(NAIL)
        partial = b.nail_configuration(self.sweep(checks, TOES), "toenail", "left")
        self.assertTrue(partial["any"] and partial["variation"])
        self.assertIsNone(partial["exactly_one"])
        self.assertEqual(partial["coverage"]["counts"]["not_examined"], 1)
        checks[TOES[4]] = excluded(NAIL)
        self.assertTrue(b.nail_configuration(self.sweep(checks, TOES), "toenail", "left")["exactly_one"])
        with self.assertRaises(ValueError):
            b.nail_configuration(self.sweep({}, TOES[:4]), "toenail", "left")

    def test_display_and_underlying_treatment(self):
        display = b.Unit("beauty_nail_display", "toenail", "left", 1)
        packet = self.sweep({display: excluded(display.feature_id),
                             TOES[0]: dict(visibility="occluded", limitation="Closed shoe")},
                            [display, TOES[0]])
        self.assertEqual([r["answer"]["status"] for r in packet["rows"]], ["absent", "not_observable"])
        none = self.sweep({display: dict(visibility="not_applicable", limitation="Out of roster")},
                          [display])
        self.assertEqual(b.coverage(none, display.feature_id)["counts"]["not_applicable"], 1)
        self.assertTrue(all(v is None for v in b.coverage(none, display.feature_id)["rates"].values()))

    def test_coverage_gain_and_disagreement_across_matching_views(self):
        front = self.sweep({TOES[0]: positive(NAIL)}, TOES)
        side = self.sweep({TOES[0]: excluded(NAIL), TOES[1]: positive(NAIL)}, TOES, view_id="side")
        crop = self.sweep({TOES[0]: positive(NAIL)}, TOES, view_id="crop")
        args = dict(region="toenail", side="left", common_views=["front"], aligned=True)
        comparison = b.compare_sources([front, side, crop], NAIL, **args)
        self.assertEqual(comparison["common"]["evidence"], .2)
        self.assertEqual(comparison["combined"]["evidence"], .4)
        self.assertEqual(comparison["combined"]["eligible"], 5)
        disputed, = comparison["combined"]["disagreements"]
        self.assertEqual(disputed["side"]["digit"], 1)
        self.assertEqual(comparison["per_view"]["front"]["view"]["capture_id"],
                         comparison["per_view"]["crop"]["view"]["capture_id"])
        for bad in (front, self.sweep({}, TOES[1:], view_id="side"),
                    self.sweep({}, TOES, view_id="turn", state_id="turn")):
            with self.assertRaises(ValueError):
                b.compare_sources([front, bad], NAIL, **args)

    def test_wrong_scope_and_stale_matches_rejected(self):
        for params in [dict(subject_id="B"), dict(view_id="second"), dict(match_revision=2),
                       dict(state_id="turn"), dict(state_id=None), dict(event_id="other"),
                       dict(mirrored="unknown"), dict(roster=TOES*2), dict(roster=[])]:
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.sweep({TOES[0]: positive(NAIL)}, **params)
        for args in [(NAIL, "fingernail", "both", 1), (NAIL, "toenail", "right", True),
                     (NAIL, "shoe", "left", 1), (NAIL, "toenail", "left", None),
                     ("beauty_lip_outline", "cheek", "right", None)]:
            with self.assertRaises(ValueError):
                b.Unit(*args)
        evidence.review(self.db, "E", "front", "disputed", "a", reviewer="fixture",
                        basis="Mismatch", expected_revision=1)
        with self.assertRaises(ValueError):
            self.sweep({})

    def test_all_seven_answers_round_trip_with_scoped_evidence(self):
        obs.add_entity(self.db, "E", "a", "nail", "region", "First toenail", subject_id="A")
        cases = [
            ({}, []),
            (positive(NAIL), [link(clue="Red inside the nail boundary")]),
            (excluded(NAIL), [link(clue="Whole plate is pale")]),
            (dict(visibility="partial", note="Pale edge"), [
                link(clue="Pale edge", visibility="partial", limitation="Strap")]),
            (dict(visibility="occluded", limitation="Strap"), [
                link(clue="Concealed by strap", visibility="occluded", limitation="Strap")]),
            (dict(visibility="not_applicable", limitation="Excluded in this scenario"), []),
            (dict(visibility="conflicting", limitation="Aligned views disagree"), [
                link(clue="Red inside edge"), link("side", "Pale field", role="challenge")]),
        ]
        for cues, links in cases:
            answer = b.assess(NAIL, cues)
            pin = obs.record(self.db, "E", "nail", NAIL, region="toenail 1", side="left",
                             state_id="approach", rule_revision=self.rules[NAIL], method=b.METHOD,
                             author="fixture", origin="software", evidence=links,
                             qualifier="synthetic scenario " + answer["status"], **answer)
            stored = obs.detail(self.db, "E", pin)
            self.assertEqual(stored["stage"], "draft")
            for key, value in answer.items():
                self.assertEqual(stored[key], value)
        self.assertEqual({r["status"] for r in obs.current(self.db, "E")}, set(obs.STATUSES))

    def test_same_wearer_configuration_and_partial_negative(self):
        eye = b.Unit("beauty_eye_extension", "eye", "left")
        brow = b.Unit("beauty_brow_low_contrast", "brow", "left")
        eyes = self.sweep({eye: positive(eye.feature_id)}, [eye, brow])
        self.assertIsNone(b.configuration([(eyes, eye), (eyes, brow)])["matches"])
        no = self.sweep({eye: excluded(eye.feature_id)}, [eye, brow])
        self.assertFalse(b.configuration([(no, eye), (no, brow)])["matches"])
        brows = self.sweep({brow: positive(brow.feature_id)}, [brow], view_id="side")
        with self.assertRaises(ValueError):
            b.configuration([(eyes, eye), (brows, brow)])
        self.assertTrue(b.configuration([(eyes, eye), (brows, brow)], aligned=True)["matches"])
        for other in [self.sweep({}, [brow], state_id="turn", view_id="turn"),
                      self.sweep({}, [brow], subject_id="B", appearance_id="b",
                                 state_id=None, view_id="second")]:
            with self.assertRaises(ValueError):
                b.configuration([(eyes, eye), (other, brow)], aligned=True)

    def test_separate_attribution_and_match_revision_chains(self):
        self.install("beauty_product")
        for i in (1, 2):
            obs.add_entity(self.db, "E", "a", f"n{i}", "region", f"toenail {i}", subject_id="A")
        source = dict(source_id="notes", locator="p. 1", author="reader", reason="test",
                      statement="Synthetic product X reported.")
        show = obs.add_claim(self.db, "E", "show", scope="collection", **source)
        scope = dict(scope="entity", appearance_id="a", entity_id="n1", region="toenail 1",
                     side="left", state_id="approach")
        nail = obs.add_claim(self.db, "E", "nail", **scope, **source)
        mapping = dict(kind="product", date="2026-12-01")
        cues = b.attributed_cues(self.db, "E", nail, **mapping)
        with self.assertRaises(ValueError):
            b.assess("beauty_product", b.attributed_cues(self.db, "E", show, **mapping))
        with self.assertRaises(ValueError):
            b.assess("beauty_product", dict(cues, kind="credit"))
        with self.assertRaises(ValueError):
            b.assess(NAIL, cues)
        proposal = b.assess("beauty_product", cues)
        common = dict(region="toenail 1", side="left", state_id="approach",
                      method=b.METHOD, author="fixture", origin="software")
        for entity_id, claim in [("n1", show), ("n2", nail)]:
            with self.assertRaises(ValueError):
                obs.record(self.db, "E", entity_id, "beauty_product", basis="claim", claims=[claim],
                           rule_revision=self.rules["beauty_product"], **common, **proposal)
        document = obs.record(self.db, "E", "n1", "beauty_product", basis="claim", claims=[nail],
                              rule_revision=self.rules["beauty_product"], **common, **proposal)
        draft = obs.record(self.db, "E", "n1", NAIL, rule_revision=self.rules[NAIL], **common,
                           evidence=[link(clue="Plate visible, bow separate")],
                           **b.assess(NAIL, excluded(NAIL)))
        self.assertEqual(obs.detail(self.db, "E", document)["inputs"], [nail])
        self.assertEqual(obs.detail(self.db, "E", draft)["status"], "absent")
        self.assertEqual(obs.current(self.db, "E", stage="adjudication"), [])
        obs.add_claim(self.db, "E", "nail", previous=nail, **scope, **source)
        self.assertFalse(obs.detail(self.db, "E", document)["current"])
        self.assertTrue(obs.detail(self.db, "E", draft)["current"])
        with self.assertRaises(ValueError):
            b.attributed_cues(self.db, "E", nail, **mapping)

    def test_regional_front_does_not_settle_rear_family_and_variant(self):
        front = b.Unit("beauty_hair_sweep", "hairline", "central")
        tail = b.Unit("beauty_ponytail", "nape", "central")
        bun = b.Unit("beauty_bun", "nape", "central")
        waves = b.Unit("beauty_hair_waves", "lengths", "central")
        roster = [front, tail, bun, waves]
        spec = dict(principle="Swept front with bounded tail", required=[front, tail],
                    alternative=[bun], allowed_changes=["strand pattern"],
                    variants={"waved": [waves]})
        packet = self.sweep({front: positive(front.feature_id)}, roster)
        unknown = b.family_candidate(packet, **spec)
        self.assertIsNone(unknown["member"])
        checks = {tail: positive(tail.feature_id), bun: excluded(bun.feature_id)}
        def paired():
            detail = self.sweep(checks, roster, view_id="side")
            return b.family_candidate(packet, aligned_views={k: detail for k in checks}, **spec)
        base = paired()
        self.assertTrue(base["member"])
        self.assertIsNone(base["variants"]["waved"])
        checks[waves] = positive(waves.feature_id)
        self.assertTrue(paired()["variants"]["waved"])

    def test_audit_includes_skipped_sites_and_rule_pins(self):
        packet = self.sweep({TOES[1]: positive(NAIL)}, TOES)
        kwargs = dict(revisions=self.rules, exposure="unknown", selection="stress",
                      conditions=dict(scale="low", light="cast", contrast="weak"), group="fixture")
        snap = b.audit_snapshot(self.db, packet, **kwargs)
        self.assertFalse(snap["independent_evaluation"])
        self.assertEqual(len(snap["packet"]["rows"]), 5)
        self.assertEqual(snap, b.audit_snapshot(self.db, packet, **kwargs))
        self.assertNotEqual(snap["fingerprint"],
                            b.audit_snapshot(self.db, self.sweep({}, TOES), **kwargs)["fingerprint"])
        modified = deepcopy(packet)
        modified["rows"][0]["answer"]["status"] = "absent"
        with self.assertRaises(ValueError):
            b.audit_snapshot(self.db, modified, **kwargs)
        obs.define_rule(self.db, NAIL, b.FEATURES[NAIL], previous=self.rules[NAIL],
                        author="tester", reason="Synthetic rule update")
        with self.assertRaises(ValueError):
            b.audit_snapshot(self.db, packet, **kwargs)
