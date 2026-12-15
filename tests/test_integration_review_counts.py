"""Keep inspection, D44 estimates and frozen review scores aligned on synthetic data."""

from runway_core import inspection, measurement as m, observations as obs, visual
from tests.test_phase5a_measurement import Fixture, META, target
from tests.test_phase5f_scoring import ReviewCase


class ReviewCounts(Fixture):
    def setUp(self):
        super().setUp()
        self.r = self.roster(self.targets(target("a")))

    def check_gap(self, reason):
        question, = [t for t in inspection.report(self.c, "E")["tasks"]
                     if t["kind"] == "question" and t["side"] == "left" and not t["qualifier"]]
        self.assertEqual(question["status"], reason)
        report = self.result(self.r)
        self.assertEqual(report["gaps"], {reason: 1})
        counts = report["counts"]
        self.assertEqual((counts["eligible"], counts["present"], counts["absent"],
                          counts["unresolved"], counts["coverage"]), (1, 0, 0, 1, 0))
        self.assertEqual((counts["minimum"], counts["maximum"]), (0, 1))
        self.assertIsNone(counts["resolved_share"])

    def test_human_decision_cannot_promote_a_software_review_or_exclude_the_target(self):
        first = self.read(stage="assisted", origin="software", unproposed=True)
        decision = self.read(stage="adjudication", inputs=[first])
        self.check_gap("unsupported_origin")
        other = self.read(stage="assisted", origin="unspecified", unproposed=True,
                          previous=first, status="not_applicable")
        self.read(stage="adjudication", status="not_applicable", inputs=[other], previous=decision)
        self.check_gap("unsupported_origin")

    def test_only_same_question_reopens_measurement_until_adjudicated(self):
        first = self.read(stage="assisted", unproposed=True)
        decision = self.read(stage="adjudication", inputs=[first])
        saved = m.measure(self.c, "E", "answer", roster_revision=self.r, **META)
        self.read(stage="assisted", unproposed=True, side="right")
        self.read(stage="assisted", unproposed=True, qualifier="another")
        self.assertTrue(self.detail(saved)["current"])
        later = self.read(stage="assisted", unproposed=True, author="second", status="absent")
        self.check_gap("outstanding_review")
        self.assertEqual(self.detail(saved)["invalid"], ["readings_or_coverage"])
        historical = self.detail(saved)["payload"]["reports"]["fixed"]["counts"]
        self.assertEqual(historical["present"], 1)
        self.read(stage="adjudication", inputs=[later, first], previous=decision)
        self.assertEqual(self.result(self.r)["counts"]["present"], 1)
        self.assertFalse(self.detail(saved)["current"])

    def test_new_review_of_item_independence_invalidates_owner_count(self):
        self.rules.update(visual.install_rules(self.c, ["garments", "surfaces"])["revisions"])
        feature = "surfaces_leather_like"
        obs.add_entity(self.c, "E", "a", "upper", "component", "upper",
                       subject_id="subject-a", parent_id="shoe-a")
        self.intake(targets=[target("a", target_id="upper", feature=feature, region="whole",
                                    unit="component")])
        owner = dict(feature_id="garments_independence", region="whole")
        pin = self.judge(value="Independent garment", **owner)
        args = dict(feature_id=feature, unit="physical_item",
                    bindings=[dict(target_id="upper", entity_id="upper", independence_revision=pin)])
        roster = self.roster(name="items", **args)
        self.judge(feature_id=feature, entity_id="upper", region="whole")
        saved = m.measure(self.c, "E", "material", roster_revision=roster, **META)
        self.assertEqual(self.result(roster)["counts"]["present"], 1)
        self.read(stage="assisted", author="second", unproposed=True, status="indeterminate", **owner)
        self.assertFalse(self.detail(roster)["current"])
        self.assertFalse(self.detail(saved)["current"])
        with self.assertRaisesRegex(ValueError, "independence"):
            self.roster(name="reused", **args)


class IndependentReview(ReviewCase):
    def test_late_blind_review_reopens_reference_but_not_frozen_prediction(self):
        split = self.task("toe_exposure")
        self.read()
        frozen = self.freeze(split)
        self.judge()
        self.assertEqual(self.audit(frozen)["scores"]["resolved_references"], 1)
        self.read(stage="blind", author="second", status="absent")
        self.assertTrue(self.detail(frozen)["current"])
        result = self.audit(frozen)
        self.assertEqual(result["scores"]["resolved_references"], 0)
        self.assertEqual(result["reference_counts"]["present"], 0)
        self.assertEqual(len(result["unlinked_blind_revisions"]), 1)
