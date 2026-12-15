"""Synthetic Edition 5 readings. No media, evidence delivery or human decisions."""

from copy import deepcopy
from decimal import Decimal
import unittest

from runway_core import beauty, garments, geometry, styling, surfaces
from runway_core.observations.definitions import DEFINITIONS, EDITION
from runway_core.values import (compare_answers, coverage, feature_spec, interpret,
                                interpret_answer, parse_labels, parse_quantity,
                                validate_answer, value_kind)


def present(feature, value=None, qualifier="", **fields):
    return interpret_answer(feature, qualifier, "present", value, **fields)


def reading(module, feature, cues, qualifier=""):
    saved = deepcopy(cues)
    reply = module.assess(feature, cues)
    validate_answer(feature, qualifier, reply["status"], reply.get("value"), cues=cues)
    if saved != cues:
        raise AssertionError("Input cues changed")
    return interpret(dict(reply, feature_id=feature, qualifier=qualifier,
                          basis=module.FEATURES[feature]["bases"][0]))


class Catalog(unittest.TestCase):
    def test_domain_catalog_and_starter_questions(self):
        report = coverage()
        known = set()
        for module in (beauty, garments, geometry, styling, surfaces):
            mapped = report["domains"][module.__name__.split(".")[-1]]
            self.assertEqual(set(mapped), set(module.FEATURES))
            self.assertTrue(known.isdisjoint(mapped))
            known.update(mapped)
            for key, kind in mapped.items():
                self.assertIn(kind, ("binary", "categorical", "ordinal", "numeric", "multilabel",
                                     "relationship", "transformation", "unknown"))
                self.assertEqual(value_kind(key), kind)
                self.assertEqual(key in report["unsupported"], kind == "unknown")
                self.assertEqual(feature_spec(key).bases, tuple(module.FEATURES[key]["bases"]))
        self.assertEqual(len(known), 221)
        self.assertLessEqual(DEFINITIONS.keys(), known)
        self.assertEqual(set(report["unsupported"]), {"garments_attribution", "beauty_product",
                         "beauty_credit", "beauty_intent", "beauty_execution", "beauty_intervention"})
        report["domains"].clear()
        self.assertEqual(len(coverage()["domains"]), 5)

    def test_shipped_domain_examples(self):
        for module in (beauty, garments, geometry, styling, surfaces):
            for example in module.examples():
                key, cues = example["feature_id"], example["cues"]
                with self.subTest(feature=key):
                    answer = reading(module, key, cues, cues.get("form", ""))
                    self.assertEqual(answer.status, example["expected_status"])
                    self.assertFalse(answer.unsupported)

    def test_positive_negative_and_open_in_each_domain(self):
        cases = [
            (garments, "toe_exposure",
             dict(front="peep", edge_traced=True, at_edge="hosiery"),
             dict(front="closed", edge_traced=True, enclosure_inspected=True), dict(mark="groove")),
            (geometry, "attachment", dict(signs=["junction_traced", "joined_edges"]),
             dict(signs=["junction_traced", "whole_junction", "separated"], coverage="Entire junction"),
             dict(signs=["overlap"])),
            (surfaces, "surfaces_gloss", dict(sharp_highlight=True, shifts_with_geometry=True),
             dict(inspected_scope="Full surface", contrary_evidence="Diffuse only"), dict(sharp_highlight=True)),
            (styling, "layering", dict(boundaries_traced=True, order="first_outside", order_cue="return"),
             dict(boundaries_traced=True, order="separate", order_cue="depth", coverage="Whole route"),
             dict(projection_only=True, boundaries_traced=True)),
            (beauty, "beauty_ponytail", *self._ponytail()),
        ]
        for module, feature, *cues in cases:
            with self.subTest(feature=feature):
                if module is not surfaces:
                    cues = [dict(c, visibility="clear") for c in cues]
                positive, negative, open_case = [reading(module, feature, c) for c in cues]
                self.assertEqual([positive.present, negative.present, open_case.present], [True, False, None])
                self.assertFalse(compare_answers(positive, negative).equal)
                self.assertTrue(compare_answers(negative, negative).equal)
                self.assertIsNone(compare_answers(negative, open_case).equal)
                self.assertIsNone(compare_answers(open_case, open_case).presence_equal)

    @staticmethod
    def _ponytail():
        rule = beauty.TESTS["beauty_ponytail"]
        context = rule.context.split()
        return (dict(observed=context + rule.positive.split()),
                dict(observed=context + [rule.negative], negative_coverage="All lengths and anchors"),
                dict(observed=context))

    def test_all_d38_states_and_no_negative_from_omission(self):
        for status in ("indeterminate", "not_examined", "not_observable", "conflicting", "not_applicable"):
            answer = interpret_answer("toe_exposure", "", status)
            self.assertEqual(answer.status, status)
            self.assertIsNone(answer.present)
            expected = "not_applicable" if status == "not_applicable" else "unknown"
            self.assertEqual(compare_answers(answer, answer).outcome, expected)
        for status, value in [("negative", None), ("absent", "none"), ("indeterminate", "block"),
                              ("present", " "), ("present", 0), ("not_applicable", "unavailable")]:
            with self.subTest(status=status), self.assertRaises(ValueError):
                validate_answer("garments_heel_shape", "", status, value)

    def test_raw_statements_and_custom_features_are_not_classified_as_measurements(self):
        for key in ("garments_attribution", "beauty_product", "garments_new_custom", "new_custom"):
            answer = present(key, "width 2 cm", "reported", basis="claim")
            self.assertEqual(answer.kind, "unknown")
            self.assertEqual(answer.value, "width 2 cm")
            self.assertIsNone(answer.quantity)
            self.assertEqual(compare_answers(answer, answer).outcome, "incomparable")
            validate_answer(key, "local", "present", "custom", cues={"target": "other"})
        for key in DEFINITIONS:
            self.assertIsNone(validate_answer(key, "silk" if key == "component_material" else "",
                                              "present", None))

    def test_revised_question_is_retained_without_imposing_the_original_vocabulary(self):
        feature = "garments_heel_shape"
        rule = dict(feature_id=feature, rule_revision=1, previous=None,
                    methodology=EDITION, definition=deepcopy(garments.FEATURES[feature]))
        original = dict(feature_id=feature, rule_revision=1, qualifier="block", value="block",
                        status="present", rule=rule)
        self.assertTrue(compare_answers(original, original).equal)
        revised = dict(original, rule_revision=2, value="new term",
                       rule=dict(rule, rule_revision=2, previous=1))
        self.assertEqual(interpret(revised).value, "new term")
        self.assertEqual(compare_answers(revised, revised).outcome, "incomparable")
        rule["definition"]["preferred"] = "New scope"
        self.assertEqual(compare_answers(original, original).outcome, "incomparable")

    def test_starter_variants_remain_available_without_inferred_synonyms(self):
        for feature in ("attachment", "toe_division", "toe_exposure", "regional_beauty",
                        "bag_support", "interaction", "layering", "family_membership"):
            for variant in DEFINITIONS[feature]["variants"]:
                with self.subTest(feature=feature, variant=variant):
                    self.assertFalse(present(feature, variant).unsupported)
        for label in ("unknown", "indeterminate", "absent"):
            with self.assertRaises(ValueError):
                present("toe_exposure", label)


class Propositions(unittest.TestCase):
    def test_crossed_targets_fail_even_before_resolution(self):
        key = "garments_heel_shape"
        self.assertEqual(value_kind(key), "categorical")
        for status, value, cues in [("present", "block", None),
                                    ("present", "block", dict(target="block")),
                                    ("present", "stiletto", dict(target="block")),
                                    ("indeterminate", None, dict(target="block"))]:
            with self.subTest(cues=cues, value=value), self.assertRaises(ValueError):
                validate_answer(key, "stiletto", status, value, cues=cues)
        self.assertIsNone(validate_answer(key, "stiletto", "present", "stiletto", cues=dict(target="stiletto")))
        self.assertIsNone(validate_answer(key, "stiletto", "not_observable", None, cues={}))

    def test_all_garment_targets_bind_to_their_actual_answer(self):
        for key in garments.FEATURES:
            for target, observed in garments.question(key).get("targets", {}).items():
                with self.subTest(feature=key, target=target):
                    answer = reading(garments, key, dict(visibility="clear", target=target,
                                                        observed=observed), target)
                    self.assertEqual(answer.value, target)
                    self.assertTrue(answer.present)

    def test_none_is_a_supported_ordinal_answer(self):
        key = "garments_shoulder_coverage"
        levels = ["none", "minimal", "partial", "full"]
        answers = [present(key, level) for level in levels]
        result = compare_answers(answers[-1], answers[0])
        self.assertTrue(result.presence_equal)
        self.assertFalse(result.equal)
        self.assertEqual(result.order, 1)
        self.assertIsNone(result.difference)
        self.assertEqual([compare_answers(a, b).order for a, b in zip(answers, answers[1:])], [-1]*3)

    def test_named_form_and_targeted_claim(self):
        for key, role, term, other in [("form_presence", "form", "skirt", "dress"),
                                       ("component_material", "target", "silk", "wool"),
                                       ("surfaces_color_name", "target", "umber", "ochre")]:
            with self.subTest(key=key):
                validate_answer(key, term, "present", term, cues={role: term})
                with self.assertRaises(ValueError):
                    validate_answer(key, term, "absent", None, cues={role: other})
                with self.assertRaises(ValueError):
                    validate_answer(key, term, "present", other)
        # The reported word differs from the target, so the claim remains open.
        validate_answer("component_material", "silk", "indeterminate", None,
                        cues=dict(target="silk", reported="wool"))
        self.assertEqual(present("form_presence", "skirt-like").value, "skirt-like")

    def test_scope_projection_and_attribute_are_distinct_from_the_answer(self):
        for key, scope, value in [("interaction", "front", "first obscures second"),
                                  ("beauty_overlap", "view-3", "Projected beauty overlap"),
                                  ("garments_side_presence", "ear ornament", "Object visible"),
                                  ("styling_contrast", "hue", "hue contrast"),
                                  ("styling_color_match", "family", "family match"),
                                  ("styling_operation", "integrated panel", "integration"),
                                  ("styling_orientation", "outer face", "inside_out")]:
            with self.subTest(feature=key):
                self.assertIsNone(validate_answer(key, scope, "present", value))
        with self.assertRaises(ValueError):
            validate_answer("styling_color_match", "family", "present", "named match")
        with self.assertRaises(ValueError):
            validate_answer("styling_contrast", "hue", "present", "surface contrast")

    def test_support_vs_placement_and_multiple_loads(self):
        packet = dict(visibility="clear", placement="underarm", body_located=True)
        position = reading(garments, "garments_bag_placement", packet)
        load = reading(garments, "bag_support", packet)
        self.assertTrue(position.present)
        self.assertIsNone(load.present)
        self.assertEqual(compare_answers(position, load).outcome, "incomparable")
        for key, value in [("bag_support", "underarm"), ("garments_bag_placement", "Shared support")]:
            with self.assertRaises(ValueError):
                present(key, value)
        a = present("garments_bag_other_load", "wrist, direct grip")
        b = present("garments_bag_other_load", "direct grip, wrist")
        self.assertTrue(compare_answers(a, b).equal)

    def test_transformation_keeps_operation_and_reference(self):
        key = "garments_transformation"
        a = present(key, "integration", reference="sleeve")
        b = present(key, "displacement", reference="sleeve")
        self.assertFalse(compare_answers(a, b).equal)
        self.assertIsNone(compare_answers(a, present(key, "integration", reference="collar")).equal)
        with self.assertRaises(ValueError):
            validate_answer(key, "integration", "present", "reconstruction")
        with self.assertRaises(ValueError):
            validate_answer("styling_operation", "integration", "present", "integration",
                            cues=dict(operation="reconstruction"))


class Comparisons(unittest.TestCase):
    def test_labels_are_sets_only_for_declared_questions(self):
        key = "geometry_shape"
        a = present(key, "boxy, linear")
        b = present(key, '["linear","boxy"]')
        self.assertTrue(compare_answers(a, b).equal)
        diff = compare_answers(a, present(key, "linear, asymmetric"))
        self.assertEqual((diff.shared, diff.left_only, diff.right_only), ({"linear"}, {"boxy"}, {"asymmetric"}))
        self.assertFalse(diff.equal)
        for text in ("", "[]", "linear, linear", "linear,", '["linear",null]', "boxy, imagined"):
            with self.assertRaises(ValueError):
                parse_labels(key, text)
        with self.assertRaises(ValueError):
            parse_labels("styling_fastening", "engaged, extent unresolved")
        partial = present("styling_fastening", "engaged, extent unresolved")
        self.assertTrue(partial.partial)
        self.assertFalse(partial.labels)
        self.assertIsNone(compare_answers(partial, present("styling_fastening", "fully engaged")).equal)

    def test_all_geometry_terms(self):
        for feature in geometry.FEATURES:
            for label, signs in geometry.criteria(feature)["positive"].items():
                with self.subTest(feature=feature, label=label):
                    answer = reading(geometry, feature, dict(visibility="clear", signs=signs))
                    self.assertFalse(answer.unsupported)
                    self.assertTrue(compare_answers(answer, answer).equal)
                    if feature_spec(feature).multiple:
                        self.assertIn(label, answer.labels)

    def test_conflicting_sets_and_compatible_descriptors(self):
        for key, value in [("geometry_proportion", "short over long, long over short"),
                           ("geometry_fold_construction", "box pleat, inverted box pleat")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                present(key, value)
        roles = "shapes, reinforces"
        self.assertEqual(present("geometry_line_role", roles).labels, {"shapes", "reinforces"})

    def test_actual_numeric_formats_are_distinct_from_descriptions(self):
        claim = dict(visibility="clear", basis="claim", stated_measure="15.25", units="cm",
                     dimension="handle drop", variant_matched=True, source_scope="entity")
        amount = reading(garments, "garments_bag_dimension", claim, "handle drop")
        self.assertEqual(amount.quantity.amount, Decimal("15.25"))
        self.assertEqual(amount.basis, "claim")
        with self.assertRaises(ValueError):
            validate_answer("garments_bag_dimension", "handle drop", "present", "handle drop 16 cm", cues=claim)
        with self.assertRaises(ValueError):
            validate_answer("garments_bag_dimension", "handle drop", "present", amount.value,
                            cues=dict(claim, basis="visual"))
        self.assertTrue(present("garments_toe_outline", "width 15 cm").unsupported)

    def test_d39_partial_identity_and_declared_depth(self):
        key = "garments_identity"
        cues = dict(visibility="clear", whole_object_traced=True, form="Western shirt",
                    observed=["opposing_fronts", "placket", "collar", "separate_cuffs"])
        parent = reading(garments, key, cues, "Western shirt")
        self.assertEqual(parent.depth, 3)
        self.assertEqual(parent.path[-1], "shirt")
        self.assertEqual(parent.alternatives, ("Western shirt",))
        self.assertTrue(parent.missing and parent.uncertainty and parent.partial)
        specific = present(key, "Western shirt", "Western shirt", basis="visual")
        self.assertEqual(specific.depth, 4)
        self.assertIsNone(compare_answers(parent, specific).equal)
        self.assertTrue(compare_answers(parent, specific, depth=3).equal)
        self.assertIsNone(compare_answers(parent, specific, depth=4).equal)
        broad = present(key, "shirt or blouse", "Western shirt", basis="visual")
        self.assertIsNone(compare_answers(broad, specific).equal)
        self.assertTrue(compare_answers(broad, specific, depth=2).equal)
        with self.assertRaises(ValueError):
            present(key, "garment > skirt > Western shirt")
        self.assertTrue(present(key, "Mary Jane").unsupported)

    def test_hidden_endpoint_and_generic_toe_opening(self):
        for key, broad, exact in [("garments_shaft_extent", "at least midcalf", "midcalf"),
                                  ("toe_exposure", "Toe opening", "Peep aperture"),
                                  ("bag_support", "Shoulder support", "Shared support")]:
            a, b = present(key, broad), present(key, exact)
            self.assertTrue(a.present and a.partial)
            self.assertTrue(compare_answers(a, b).presence_equal)
            self.assertIsNone(compare_answers(a, b).equal)

    def test_numeric_dimension_unit_and_exact_difference(self):
        key = "garments_bag_dimension"
        a = present(key, "width 12.50 cm", basis="claim")
        b = present(key, "width 12.501 cm", basis="claim")
        self.assertEqual(a.quantity.amount, Decimal("12.50"))
        self.assertEqual(compare_answers(a, b).difference, Decimal("-0.001"))
        self.assertFalse(compare_answers(a, b).equal)
        self.assertTrue(compare_answers(a, present(key, "width 12.5 cm", basis="claim")).equal)
        for other in ("height 12.50 cm", "width 125 mm"):
            result = compare_answers(a, present(key, other, basis="claim"))
            self.assertEqual(result.outcome, "incomparable")
            self.assertIsNone(result.difference)
        with self.assertRaises(ValueError):
            present(key, "width 12 cm", qualifier="height")
        for raw in ("width 12", "12 cm", "width 0 cm", "width -1 cm", "width NaN cm", "mini 2 cm",
                    "width 1 cm x 2 cm", "width 12 50"):
            with self.subTest(value=raw), self.assertRaises(ValueError):
                parse_quantity(key, raw)
        with self.assertRaises(ValueError):
            parse_quantity("garments_bag_scale", "width 12 cm")

    def test_long_decimals_are_not_rounded_into_agreement(self):
        key = "garments_bag_dimension"
        a = present(key, "capacity 1.12345678901234567890123456789 cm³")
        b = present(key, "capacity 0.1 cm³")
        self.assertEqual(compare_answers(a, b).difference, Decimal("1.02345678901234567890123456789"))
        huge = present(key, "capacity 1e99999999999 cm³")
        self.assertEqual(compare_answers(huge, b).outcome, "incomparable")

    def test_projection_direction_ratio_and_endpoint_evidence(self):
        key = "styling_bag_projection"
        a = present(key, "20 px outward (0.25 reference spans)")
        self.assertEqual(a.quantity.reference_spans, Decimal("0.25"))
        self.assertEqual(a.quantity.dimension, "outward")
        b = present(key, "18 px outward")
        self.assertIsNone(compare_answers(a, b).equal)
        self.assertEqual(compare_answers(a, b, matched_endpoints=True).difference, 2)
        with self.assertRaises(ValueError):
            present(key, "20 px below")
        self.assertEqual(present("styling_extension", "20 px below").quantity.dimension, "below")

    def test_predicate_direction_and_qualifier(self):
        row = dict(feature_id="interaction", qualifier="front", status="present", value="first obscures second",
                   participants=[{"entity_id": "scarf"}, {"entity_id": "shirt"}])
        a = interpret(row)
        self.assertEqual(a.participants, ("scarf", "shirt"))
        for change in (dict(participants=["shirt", "scarf"]), dict(qualifier="side"), dict(state_id="turn"),
                       dict(current=False), dict(rule_revision=2), dict(region="shoulder")):
            self.assertEqual(compare_answers(a, dict(row, **change)).outcome, "incomparable")
        attached = dict(row, feature_id="attachment", value="physical join")
        self.assertTrue(compare_answers(attached, dict(attached, participants=["shirt", "scarf"])).equal)

    def test_claim_and_visual_are_not_interchangeable(self):
        named = dict(feature_id="form_presence", qualifier="dress", value="dress", status="present")
        self.assertIsNone(compare_answers(dict(named, basis="claim"), dict(named, basis="visual")).equal)
        with self.assertRaises(ValueError):
            interpret(dict(named, kind="measurement", revision_id=1))
