"""Synthetic research cases. No inventory, manifest or image dependencies."""

from fractions import Fraction
from itertools import combinations
from unittest import TestCase

from metrics import (STATUSES, Pairing, Reading, conjunction, eligibility_scenarios,
                     matched_agreement, prevalence)


def reading(unit, status, disputed=False):
    return Reading(unit, status, negative_supported=status == "absent", disputed=disputed)


SCOPE = dict(scope="synthetic looks", feature="scrunched sleeves")


class FixedBase(TestCase):
    def test_d20_exposure_example_only(self):
        # Aggregate fixture from D44. IDs have no runway order or source mapping.
        fields = ["open"] * 29 + ["closed"] * 23 + ["split"] * 4 + [None] * 3
        classification = {"open": "present", "closed": "absent",
                          "split": "indeterminate", None: "not_examined"}
        ids = [f"synthetic-{i}" for i in range(62)]
        # Assume the scoped open/closed labels are supported for this exercise.
        rows = [reading(ids[i], classification[v]) for i, v in enumerate(fields)]
        result = prevalence(ids, rows, scope="synthetic looks", feature="open toe")
        self.assertEqual((result.present, result.absent, result.unresolved), (29, 23, 10))
        self.assertEqual((result.eligible, result.indeterminate, result.not_examined), (62, 4, 6))
        self.assertEqual(result.missing_ids, tuple(ids[-3:]))
        self.assertEqual((result.minimum, result.maximum), (29 / 62, 39 / 62))
        self.assertEqual((result.resolved_share, result.coverage), (29 / 52, 52 / 62))

    def test_all_statuses_and_a_missing_reading(self):
        result = prevalence([*STATUSES, "missing"], (reading(s, s) for s in STATUSES), **SCOPE)
        self.assertEqual(result.not_applicable, 1)
        self.assertEqual(result.eligible, 7)
        self.assertEqual(result.unresolved, 5)
        self.assertEqual(result.coverage, 2 / 7)
        self.assertEqual(result.as_dict()["conflicting"], 1)
        self.assertEqual(result.as_dict()["not_examined"], 2)

    def test_no_eligible_or_no_resolved(self):
        for ids, rows in [([], []), (["a"], [Reading("a", "not_applicable")])]:
            result = prevalence(ids, rows, **SCOPE)
            self.assertEqual(result.eligible, 0)
            for value in (result.minimum, result.maximum, result.coverage, result.resolved_share):
                self.assertIsNone(value)
        result = prevalence(["a"], [], **SCOPE)
        self.assertEqual((result.minimum, result.maximum, result.coverage), (0, 1, 0))
        self.assertIsNone(result.resolved_share)

    def test_reject_malformed_frame_or_scope(self):
        for frame in [["a", "a"], [""], [" "], [1], ["a "], "abc"]:
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                prevalence(frame, [], **SCOPE)
        for field in SCOPE:
            with self.assertRaises(ValueError):
                prevalence([], [], **dict(SCOPE, **{field: ""}))

    def test_no_unlinked_units_duplicate_views_or_silent_revisions(self):
        a = Reading("a", "present")
        for rows in [[Reading("b", "present")], [a, a], [a, reading("a", "absent")]]:
            with self.assertRaises(ValueError):
                prevalence(["a"], rows, **SCOPE)

    def test_reject_unsupported_absence_bad_status_and_ambiguous_flags(self):
        for args in [("absent",), ("absent", "false"), ("absent", 1),
                     ("present", True), ("not_applicable", False, True),
                     ("present", False, "yes"), ("unknown",), (None,)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                Reading("a", *args)

    def test_d148_scope_changes_numerator_eligibility_independently(self):
        ids = [f"look-{i}" for i in range(60)]
        common = ["present"] * 12 + ["absent"] * 18 + ["not_observable"] * 6

        def measure(scope, no_opportunity):
            statuses = common + [no_opportunity] * 24
            return prevalence(ids, (reading(i, s) for i, s in zip(ids, statuses)),
                              scope=scope, feature="scrunched sleeves")

        all_looks = measure("all looks", "absent")
        opportunities = measure("looks with established opportunities", "not_applicable")
        self.assertEqual((all_looks.minimum, all_looks.maximum), (12 / 60, 18 / 60))
        self.assertEqual((opportunities.minimum, opportunities.maximum), (12 / 36, 18 / 36))
        self.assertEqual((opportunities.resolved_share, opportunities.coverage), (12 / 30, 30 / 36))
        self.assertEqual(opportunities.not_applicable, 24)


class Dependencies(TestCase):
    def test_joint_scope_and_unknown_operands(self):
        unit = "look-4/left/stride"
        positive = Reading(unit, "present")
        negative = reading(unit, "absent")
        hidden = Reading(unit, "not_observable")
        na = Reading(unit, "not_applicable")
        for parts, status in [([positive, positive], "present"),
                              ([hidden, positive], "not_observable"),
                              ([positive, hidden, negative], "absent"),
                              ([negative, na], "not_applicable")]:
            self.assertEqual(conjunction(unit, parts), reading(unit, status))
        for invalid in [[], [positive], [positive, Reading("look-4/left/turn", "present")]]:
            with self.assertRaises(ValueError):
                conjunction(unit, invalid)

    def test_joint_eligibility_survives_known_negative(self):
        conditional = conjunction("a", [reading("a", "present", disputed=True),
                                        reading("a", "absent")])
        self.assertTrue(conditional.disputed)
        with self.assertRaises(ValueError):
            prevalence(["a"], [conditional], **SCOPE)
        results = eligibility_scenarios(["a"], [conditional],
                                        {"include": {"a": True}, "exclude": {"a": False}}, **SCOPE)
        self.assertEqual(results["include"].maximum, 0)
        self.assertIsNone(results["exclude"].maximum)

    def test_pair_assignments_change_together_and_missing_stays_eligible(self):
        rows = [reading("a", "present", True), reading("b", "indeterminate", True)]
        assignments = {"both": {"a": True, "b": True}, "neither": {"a": False, "b": False}}
        results = eligibility_scenarios(iter(["a", "b", "c"]), iter(rows), assignments, **SCOPE)
        self.assertEqual(set(results), {"both", "neither"})
        self.assertEqual((results["both"].eligible, results["both"].minimum), (3, 1 / 3))
        self.assertEqual((results["neither"].eligible, results["neither"].not_applicable), (1, 2))
        self.assertEqual(results["neither"].missing_ids, ("c",))
        for invalid in [{}, {"bad": {"a": True}}, {"bad": {"a": True, "b": 0}},
                        {"bad": {"a": True, "b": False, "c": False}}]:
            with self.assertRaises(ValueError):
                eligibility_scenarios(["a", "b", "c"], rows, invalid, **SCOPE)

    def test_d155_shared_middle_classification_has_only_two_joint_outcomes(self):
        # Resolve the middle position once, then recompute both adjacent pairs.
        def adjacencies(middle):
            states = ["present", middle, "present"]
            ids = ["a-b", "b-c"]
            pairs = [conjunction(pair, [reading(pair, s) for s in states[i:i + 2]])
                     for i, pair in enumerate(ids)]
            return prevalence(ids, pairs, scope="adjacent pairs", feature="both present")

        self.assertEqual(adjacencies("not_observable").unresolved, 2)
        self.assertEqual({adjacencies(s).present for s in ("present", "absent")}, {0, 2})


class SectionComparison(TestCase):
    def test_d220_pooled_and_section_conditioned_allocations(self):
        ids = [f"look-{i}" for i in range(12)]
        warm_outfits = {0, 1, 2, 3, 4, 6}
        rows = [Pairing(unit, "first" if i < 6 else "second",
                        "warm" if i < 6 else "cool", "warm" if i in warm_outfits else "cool")
                for i, unit in enumerate(ids)]
        result = matched_agreement(ids, reversed(rows))
        self.assertEqual((result.units, result.observed), (12, 10))
        self.assertEqual((result.allocations, result.mean_agreements), (924, 6))
        self.assertEqual((result.section_allocations, result.section_mean_agreements), (1, 10))
        # Independent enumeration, counting distinct binary assignments once.
        agreements = [12 - len(set(warm) ^ warm_outfits) for warm in combinations(range(12), 6)]
        self.assertEqual(result.allocations, len(agreements))
        self.assertEqual(result.mean_agreements, Fraction(sum(agreements), len(agreements)))

    def test_nonconstant_sections_preserve_separate_margins(self):
        rows = [Pairing("a", "one", "warm", "cool"), Pairing("b", "one", "cool", "warm"),
                Pairing("c", "two", "cool", "warm"), Pairing("d", "two", "warm", "cool"),
                Pairing("e", "two", "cool", "warm")]
        result = matched_agreement([r.unit_id for r in rows], rows)
        self.assertEqual((result.observed, result.allocations, result.mean_agreements),
                         (0, 10, Fraction(12, 5)))
        self.assertEqual((result.section_allocations, result.section_mean_agreements),
                         (6, Fraction(7, 3)))

    def test_incomplete_pairing_duplicate_or_unknown_labels(self):
        a = Pairing("a", "first", "warm", "cool")
        for frame, rows in [([], []), (["a", "b"], [a]), (["a"], [a, a]), (["b"], [a])]:
            with self.assertRaises(ValueError):
                matched_agreement(frame, rows)
        with self.assertRaises(ValueError):
            Pairing("a", "first", "unknown", "cool")
