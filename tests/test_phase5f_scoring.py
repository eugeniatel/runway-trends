"""Disposable Edition 5 draft/reference comparisons. All people and cases are synthetic."""

from runway_core import evidence, garments, measurement as m, observations as obs, styling
from tests.test_phase5a_measurement import Fixture, META, target
from tests.test_phase5a_review import assignment, workload


class ReviewCase(Fixture):
    def setUp(self):
        super().setUp()
        evidence.set_permission(self.c, "E", "studio", "evaluation", "allowed",
                                reviewer="permissions", basis="Synthetic", expected_revision=0)

    def task(self, feature, *, name=None, scoring=None, selection="representative", qualifier="",
             value=None, method="cue-test", region="toe", assignments=None):
        if feature not in self.rules:
            definition = {**garments.FEATURES, **styling.FEATURES}[feature]
            self.rules[feature] = obs.define_rule(self.c, feature, definition, **META)
        bindings = []
        targets = []
        for look in ("a", "b"):
            entity = "shoe-" + look
            if feature == "styling_extension":
                self.entity(look, "edge-" + look, "component")
                entity = obs.add_relationship(self.c, "E", "pair-" + look, feature,
                                              [entity, "edge-" + look])
            key = feature + "-" + look
            bindings.append(dict(target_id=key, entity_id=entity))
            targets.append(target(look, target_id=key, feature=feature, region=region, unit="fixture"))
        self.intake(targets=targets)
        roster = self.roster(bindings, name=name or feature, feature_id=feature, qualifier=qualifier,
                             value=value)
        return m.freeze_split(self.c, "E", name or feature, roster_revision=roster, selection=selection,
                              method=method, scoring=scoring,
                              assignments=assignments or {k: assignment(k) for k in ("a", "b")}, **META)

    def freeze(self, split):
        return m.freeze_predictions(self.c, "E", split, partition="blind", **META)

    def audit(self, lock, **extras):
        work = workload(*self.detail(lock)["payload"]["decisions"])
        for record in work.values():
            record.update(extras)
        return m.audit(self.c, "E", lock, workload=work)


class TypedScoring(ReviewCase):
    def test_two_conflicting_shoulders_and_reader_disagreement(self):
        feature = "garments_shoulder_coverage"
        split = self.task(feature, region="shoulder")
        args = dict(feature_id=feature, region="shoulder")
        first = self.read("a", value="none", uncertainty="Synthetic lighting", **args)
        self.read("b", value="none", **args)
        lock = self.freeze(split)
        self.read("a", value="full", previous=first, **args)
        readers = [self.read("a", stage="blind", author=k, value=v, **args)
                   for k, v in [("one", "partial"), ("two", "full")]]
        adjudicated = self.read("a", stage="adjudication", inputs=readers, value="full", **args)
        self.judge("b", value="full", **args)
        result = self.audit(lock, route="method", rationale="Repeat disagreement")
        score = result["scores"]
        self.assertEqual(result["disagreements"], [adjudicated])
        self.assertEqual(result["routes"], {"method": 2})
        self.assertEqual(result["predictions"][feature + "-a"]["value"], "none")
        self.assertEqual(result["predictions"][feature + "-a"]["uncertainty"], "Synthetic lighting")
        self.assertEqual(result["references"][feature + "-a"]["value"], "full")
        self.assertEqual(result["error_counts"], {"different_value": 2})
        self.assertEqual((score["accuracy"], score["lower"], score["paired"]), (0, 2, 2))
        self.assertEqual(score["per_label"]["full"]["recall"], 0)
        self.assertIsNone(score["precision"])
        self.assertIsNone(result["positive_count_difference"])
        self.assertIsNone(score["automated_coverage"])
        self.assertEqual(result["by_group"]["condition"]["fixture light"]["accuracy"], 0)

    def test_specific_proposition_uses_value_test(self):
        feature = "garments_shoulder_coverage"
        split = self.task(feature, value="full", region="shoulder")
        args = dict(feature_id=feature, region="shoulder")
        self.read(value="none", **args)
        lock = self.freeze(split)
        self.judge(value="full", **args)
        audit = self.audit(lock)
        self.assertEqual(audit["procedure"]["proposition"]["value"], "full")
        self.assertEqual(audit["scores"]["false_absence"], 1)
        self.assertEqual(audit["predictions"][feature + "-a"]["value"], "none")

    def test_categorical_missing_variant_is_unscorable(self):
        feature = "garments_toe_outline"
        split = self.task(feature, qualifier="outline")
        args = dict(feature_id=feature, qualifier="outline")
        self.read(value="Round", **args)
        self.read("b", **args)
        lock = self.freeze(split)
        self.judge(value="Pointed", **args)
        self.judge("b", **args)
        result = self.audit(lock)
        self.assertEqual(result["error_counts"], {"different_value": 1, "unscorable": 1})
        self.assertEqual(result["scores"]["draft_answer_coverage"], .5)
        self.assertEqual(result["scores"]["unscorable_references"], 1)
        self.assertEqual(result["scores"]["accuracy"], 0)
        self.assertEqual(result["references"][feature + "-a"]["qualifier"], "outline")

    def test_set_agreement_label_recall_and_original_order(self):
        feature = "garments_bag_other_load"
        split = self.task(feature, region="bag")
        args = dict(feature_id=feature, region="bag")
        self.read(value="forearm, elbow", **args)
        self.read("b", value="wrist", **args)
        lock = self.freeze(split)
        self.judge(value="elbow, forearm", **args)
        self.judge("b", value="wrist, finger", **args)
        result = self.audit(lock)
        score = result["scores"]
        self.assertEqual((score["accuracy"], score["mean_jaccard"]), (.5, .75))
        self.assertEqual(score["micro_recall"], .75)
        self.assertEqual(score["per_label"]["finger"]["recall"], 0)
        self.assertEqual(result["predictions"][feature + "-a"]["value"], "forearm, elbow")

    def test_numeric_original_units_and_endpoint_limits(self):
        feature = "styling_extension"
        split = self.task(feature, scoring={"unit": "px"}, region="hem")
        args = dict(feature_id=feature, region="hem")
        self.read("a", entity_id="pair-a", value="4.5 px below (0.5 reference spans)", **args)
        self.read("b", entity_id="pair-b", value="3 cm below", **args)
        lock = self.freeze(split)
        for look in ("a", "b"):
            self.judge(look, entity_id="pair-" + look, value="6 px below", **args)
        self.assertIsNone(self.audit(lock)["scores"]["bias"])
        self.assertIsNone(self.audit(lock, matched_endpoints=False)["scores"]["bias"])
        result = self.audit(lock, matched_endpoints=True)
        score = result["scores"]
        self.assertEqual((score["compared"], score["bias"], score["mean_absolute_error"]), (1, -1.5, 1.5))
        self.assertEqual(score["unit"], "px")
        self.assertEqual(result["predictions"][feature + "-b"]["unit"], "cm")
        self.assertEqual(result["predictions"][feature + "-a"]["participants"], ["shoe-a", "edge-a"])
        self.assertIsNone(score["accuracy"])
        self.assertIsNone(result["positive_count_difference"])

    def test_numeric_reader_pairs_and_separate_unit_groups(self):
        feature = "styling_extension"
        split = self.task(feature, region="hem")
        args = dict(feature_id=feature, region="hem")
        self.read("a", entity_id="pair-a", value="35 px below", **args)
        self.read("b", entity_id="pair-b", value="4 cm below", **args)
        lock = self.freeze(split)
        readings = [self.read("a", stage="blind", entity_id="pair-a", author=author, value=value, **args)
                    for author, value in (("one", "30 px below"), ("two", "32 px below"))]
        self.read("a", stage="adjudication", inputs=readings, entity_id="pair-a", value="32 px below", **args)
        self.judge("b", entity_id="pair-b", value="4.5 cm below", **args)
        result = self.audit(lock, matched_endpoints=True)
        self.assertNotIn("difference", result["reader_comparisons"][0]["comparison"])
        self.assertIsNone(result["scores"]["bias"])
        self.assertEqual({r["unit"]: r["bias"] for r in result["scores"]["by_quantity"]},
                         {"px": 3, "cm": -.5})
        checked = self.audit(lock, matched_endpoints=True, reader_matched_endpoints=True)
        self.assertEqual(checked["reader_comparisons"][0]["comparison"]["difference"], -2)

    def test_unknown_type_has_no_generic_success(self):
        feature = "synthetic_unmapped"
        self.rules[feature] = obs.define_rule(self.c, feature, obs.rule(self.c, "toe_exposure")["definition"],
                                              **META)
        split = self.task(feature)
        self.read(value="same", feature_id=feature)
        lock = self.freeze(split)
        self.judge(value="same", feature_id=feature)
        result = self.audit(lock)
        self.assertEqual(result["scores"]["unscorable_predictions"], 1)
        self.assertIsNone(result["scores"]["accuracy"])
        self.assertNotIn("agreement", result["error_counts"])

    def test_explicit_procedure_for_an_unmapped_question(self):
        feature = "synthetic_unmapped"
        self.rules[feature] = obs.define_rule(self.c, feature, obs.rule(self.c, "toe_exposure")["definition"],
                                              **META)
        split = self.task(feature, scoring={"kind": "ordinal", "order": ["short", "medium", "long"]})
        self.read(value="short", feature_id=feature)
        lock = self.freeze(split)
        self.judge(value="long", feature_id=feature)
        result = self.audit(lock)
        self.assertEqual(result["scores"]["mean_absolute_steps"], 2)
        self.assertEqual(result["scores"]["accuracy"], 0)

    def test_d20_variant_procedure_requires_supported_detail(self):
        split = self.task("toe_exposure", scoring={"kind": "categorical"})
        self.read(value="Peep aperture")
        self.read("b", value="Toe opening")
        lock = self.freeze(split)
        self.judge(value="Fully open front")
        self.judge("b", value="Toe opening")
        result = self.audit(lock)
        self.assertEqual(result["scores"]["accuracy"], 0)
        self.assertEqual(result["scores"]["paired"], 1)
        self.assertEqual(result["errors"]["toe_exposure-b"], "unscorable")

    def test_cannot_force_binary_shoulder_score(self):
        with self.assertRaises(ValueError):
            self.task("garments_shoulder_coverage", scoring={"kind": "binary"}, region="shoulder")

    def test_omission_abstention_and_incomplete_work(self):
        feature = "garments_toe_outline"
        split = self.task(feature)
        self.read(status="indeterminate", feature_id=feature, alternatives=["Pointed", "Oblique"])
        self.read("b", "not_examined", feature_id=feature)
        lock = self.freeze(split)
        self.judge(feature_id=feature, value="Pointed")
        self.judge("b", feature_id=feature, value="Square")
        result = self.audit(lock)
        self.assertEqual(result["scores"]["per_label"]["Pointed"]["recall"], 0)
        self.assertEqual(result["scores"]["inspection_completion"], .5)
        self.assertEqual(result["error_counts"], {"withheld_positive": 1, "missed_positive": 1})
        self.assertEqual(result["abstained"], [feature + "-a"])
        self.assertEqual(result["predictions"][feature + "-a"]["alternatives"], ["Pointed", "Oblique"])
        self.assertEqual(result["silent_omissions"], [])
        self.assertEqual(result["omitted"], [feature + "-b"])
        self.assertIsNone(result["scores"]["accuracy"])
