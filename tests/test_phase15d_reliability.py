"""Synthetic fixed-gallery comparisons. No reviewed measurements or media."""

import json
import unittest
from copy import deepcopy
from fractions import Fraction
from itertools import product

from runway_core.compare.contract import contrast
from runway_core.gallery.reliability import analyze


def gallery(name, first, second=None, labels=None, disputes=()):
    second = second or "1" * len(first)
    labels = labels or "k" * len(first)
    assert len(first) == len(second) == len(labels)
    return dict(id=name, rows=[
        dict(number=i, tests={"a": a, "b": b}, lower=k,
             conflicts=["a"] if i in disputes else [], regions={})
        for i, (a, b, k) in enumerate(zip(first, second, labels), 1)])


def inputs(*galleries, **options):
    data = dict(features=["a", "b"], galleries=list(galleries))
    plan = dict(pairs=[["a", "b"]], families={}, subset="k", windows=[3], intervals={}, limit=2)
    plan.update(options)
    return data, plan


def questions(*galleries, **options):
    return analyze(*inputs(*galleries, **options))["questions"]


class EvidenceTests(unittest.TestCase):
    def test_deterministic_json_all_planned_questions_and_no_mutation(self):
        args = inputs(gallery("z", "10?"), gallery("a", "10xx", disputes=[2]),
                      pairs=[["a", "b"], ["b", "a"]], families={"test": {"z": [[3, 1]]}})
        before = deepcopy(args)
        result = analyze(*args)
        self.assertEqual(args, before)
        self.assertEqual(result, analyze(*args))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result["gallery_order"], ["z", "a"])
        self.assertEqual(list(result["questions"]), ["a", "b", "a+b", "b+a"])
        q = result["questions"]
        self.assertEqual(q["a+b"]["all"], q["b+a"]["all"])
        self.assertEqual(q["b+a"]["features"], ["b", "a"])

    def test_full_denominator_and_adverse_endpoints(self):
        q = questions(gallery("z", "10?xu"), gallery("a", "110"))["a"]["all"]
        self.assertEqual(q["rates"]["z"], dict(eligible=5, present=1, absent=1, unresolved=3,
                                              bounds=[0.2, 0.8], coverage=0.4, resolved_share=0.5))
        self.assertEqual(q["contrast"]["bounds_pp"], [-40 / 3, 140 / 3])
        self.assertEqual(q["contrast"]["direction"], "unresolved")
        self.assertIsNone(q["contrast"]["difference_pp"])
        self.assertIsNone(q["challenge"])

    def test_matches_unweighted_phase8_contract_for_small_count_ledgers(self):
        # Exhaust all possible count triples on each side through three positions.
        readings = ["1" * p + "0" * a + "?" * (n - p - a)
                    for n in range(1, 4) for p in range(n + 1) for a in range(n - p + 1)]
        for left, right in product(readings, repeat=2):
            counts = [dict(eligible=len(s), present=s.count("1"), unresolved=s.count("?"))
                      for s in (left, right)]
            q = questions(gallery("z", left), gallery("a", right), pairs=[])["a"]
            self.assertEqual(q["all"]["contrast"], contrast(*counts), (left, right))

    def test_disputes_preserve_untouched_draft_and_negative_partner(self):
        q = questions(gallery("z", "101?xu01", "11011001", disputes=[1, 2, 3, 7]))["a+b"]
        self.assertEqual(q["trace"]["z"], dict(
            present=[8], absent=[3, 6, 7], unresolved=[1, 2, 4, 5], disputed=[1, 2, 3, 7],
            reopened=[1, 2], competing=[4], insufficient=[5], unexamined=[]))
        self.assertEqual(q["all"]["rates"]["z"]["bounds"], [1 / 8, 5 / 8])
        self.assertEqual(q["all"]["as_recorded"]["rates"]["z"]["bounds"], [2 / 8, 4 / 8])

    def test_disputes_can_erase_strict_order_without_reversing_it(self):
        q = questions(gallery("z", "00"), gallery("a", "10", disputes=[1]))["a+b"]["all"]
        self.assertEqual(q["as_recorded"]["contrast"]["direction"], "higher")
        self.assertEqual(q["contrast"]["bounds_pp"], [0, 50])
        self.assertEqual(q["contrast"]["direction"], "unresolved")
        self.assertIsNone(q["challenge"])

    def test_all_unknown_and_overlapping_reasons(self):
        q = questions(gallery("z", "ux?", "x?u"), gallery("a", "u"))["a+b"]
        self.assertEqual(q["trace"]["z"]["unexamined"], [1, 3])
        self.assertEqual(q["trace"]["z"]["insufficient"], [1, 2])
        self.assertEqual(q["all"]["rates"]["z"]["coverage"], 0)
        self.assertIsNone(q["all"]["rates"]["z"]["resolved_share"])
        self.assertEqual(q["all"]["contrast"]["bounds_pp"], [-100, 100])
        self.assertIsNone(q["all"]["thirds"]["concentration"]["z"]["largest_share_of_present"])

    def test_single_gallery_and_zero_denominators(self):
        result = analyze(*inputs(gallery("z", "1"), subset="missing", families={"single": {}}, pairs=[]))
        q = result["questions"]["a"]
        self.assertEqual(len(result["questions"]), 2)
        self.assertIsNone(q["standardized"])
        self.assertIsNone(q["all"]["contrast"])
        self.assertEqual(q["all"]["rates"]["z"]["bounds"], [1, 1])
        self.assertEqual(result["thirds"]["z"], [[], [1], []])
        self.assertIsNone(q["all"]["thirds"]["omissions"]["z"][0]["remaining"]["bounds"])
        self.assertEqual(q["subset"]["rates"]["z"]["eligible"], 0)
        self.assertIsNone(q["subset"]["rates"]["z"]["coverage"])
        self.assertIsNone(q["subset"]["families"]["single"]["rates"]["z"]["bounds"])

    def test_missing_or_unusable_values_are_not_silently_dropped(self):
        for change in (lambda d, p: d["galleries"][0]["rows"][0]["tests"].pop("b"),
                       lambda d, p: d["galleries"][0]["rows"][1]["tests"].update(a="bad"),
                       lambda d, p: d["galleries"][0]["rows"][0].pop("lower"),
                       lambda d, p: p.update(pairs=[["a", "missing"]]),
                       lambda d, p: p.update(families={"overlap": {"z": [[1, 2], [2, 3]]}}),
                       lambda d, p: p.update(families={"outside": {"z": [[1, 4]]}})):
            args = inputs(gallery("z", "00?"))
            change(*args)
            with self.assertRaises(ValueError):
                analyze(*args)


class MixTests(unittest.TestCase):
    def test_both_strata_and_standardization_reverse_overall_order(self):
        q = questions(gallery("z", "1110000000", labels="kkpppppppp"),
                      gallery("a", "1111110000", labels="kkkkkkkkpp"))["a+b"]
        self.assertEqual(q["all"]["contrast"]["difference_pp"], 30)
        self.assertEqual(q["subset"]["contrast"]["difference_pp"], -25)
        self.assertTrue(q["subset"]["contrast"]["reversal"])
        self.assertTrue(q["strata"]["p"]["contrast"]["reversal"])
        mix = q["standardized"]
        self.assertEqual(mix["weights"], {"k": 0.5, "p": 0.5})
        self.assertEqual(mix["contrast"]["difference_pp"], -18.75)
        self.assertTrue(mix["contrast"]["reversal"])

    def test_mix_uses_pooled_counts_and_keeps_unknowns(self):
        q = questions(gallery("z", "1?", labels="kp"), gallery("a", "01u0", labels="kkkp"))["a"]
        mix = q["standardized"]
        self.assertEqual(mix["weights"], {"k": 2 / 3, "p": 1 / 3})
        self.assertEqual(mix["rates"]["z"]["bounds"], [2 / 3, 1])
        self.assertEqual(mix["rates"]["a"]["bounds"], [2 / 9, 4 / 9])
        self.assertEqual(mix["contrast"]["bounds_pp"], [-700 / 9, -200 / 9])

    def test_possible_reversal_does_not_assert_opposite_direction(self):
        q = questions(gallery("z", "0100", labels="kkpp"), gallery("a", "??11", labels="kkpp"))["a"]
        self.assertEqual(q["all"]["contrast"]["direction"], "higher")
        subset = q["subset"]["contrast"]
        self.assertEqual(subset["direction"], "unresolved")
        self.assertFalse(subset["reversal"])
        self.assertTrue(subset["reversal_possible"])

    def test_unshared_label_blocks_full_adjustment(self):
        q = questions(gallery("z", "01", labels="kp"), gallery("a", "0", labels="p"))["a"]
        self.assertIsNone(q["subset"]["contrast"])
        self.assertIsNone(q["subset"]["rates"]["a"]["bounds"])
        mix = q["standardized"]
        self.assertIsNone(mix["contrast"])
        self.assertEqual(mix["missing"], {"a": ["k"], "z": []})
        self.assertEqual(mix["common_support"]["eligible"], {"z": 1, "a": 1})
        self.assertEqual(mix["common_support"]["contrast"]["difference_pp"], -100)

    def test_disjoint_strata_do_not_manufacture_comparisons(self):
        q = questions(gallery("z", "1"), gallery("a", "0", labels="p"))["a"]
        shared = q["standardized"]["common_support"]
        self.assertIsNone(shared["contrast"])
        self.assertIsNone(shared["rates"])
        self.assertEqual(shared["weights"], {})


class SensitivityTests(unittest.TestCase):
    def test_alternative_families_reverse_direction_and_retain_singletons(self):
        q = questions(gallery("z", "11000"), gallery("a", "11110"), families={
            "broad": {"z": [[3, 4, 5]], "a": [[1, 2, 3, 4]]}, "narrow": {"a": [[1, 2]]}})["a+b"]
        self.assertEqual(q["all"]["contrast"]["difference_pp"], 40)
        broad = q["all"]["families"]["broad"]
        self.assertEqual(broad["rates"]["z"]["bounds"], [2 / 3, 2 / 3])
        self.assertEqual(broad["rates"]["a"]["bounds"], [0.5, 0.5])
        self.assertTrue(broad["contrast"]["reversal"])
        narrow = q["all"]["families"]["narrow"]
        self.assertEqual(narrow["rates"]["z"]["groups"], 5)
        self.assertEqual(narrow["contrast"]["difference_pp"], 35)
        self.assertFalse(narrow["contrast"]["reversal"])
        self.assertEqual(narrow["concentration"]["a"], dict(
            groups=4, groups_with_support=3, largest_share_of_present=0.5, leading_groups=[[1, 2]]))

    def test_mixed_family_rates_use_members_within_cohort(self):
        q = questions(gallery("z", "1?100", labels="kkpkp"), families={"g": {"z": [[1, 2, 3]]}})["a"]
        all_rates = q["all"]["families"]["g"]["rates"]["z"]
        self.assertEqual(all_rates["groups"], 3)
        self.assertEqual(all_rates["bounds"], [2 / 9, 1 / 3])
        self.assertEqual(all_rates["coverage"], 8 / 9)
        subset = q["subset"]["families"]["g"]
        self.assertEqual(subset["rates"]["z"]["bounds"], [1 / 4, 1 / 2])
        self.assertEqual(subset["omissions"]["z"][0]["omit_one_of"], [[1, 2]])

    def test_leave_group_out_recomputes_both_denominators(self):
        q = questions(gallery("z", "11000"), gallery("a", "11100"),
                      families={"g": {"a": [[1, 2, 3]]}})["a"]["all"]
        family = q["families"]["g"]
        positive, negative = family["omissions"]["a"]
        self.assertTrue(positive["contrast"]["reversal"])
        self.assertEqual(positive["remaining"]["eligible"], 2)
        self.assertEqual(positive["contrast"]["difference_pp"], -40)
        self.assertEqual(negative["omit_one_of"], [[4], [5]])
        self.assertEqual(negative["remaining"]["eligible"], 4)
        self.assertEqual(negative["equal_group_rates"]["groups"], 2)
        self.assertTrue(negative["equal_group_contrast"]["reversal"])
        self.assertEqual(negative["equal_group_contrast"]["difference_pp"], 10)
        self.assertEqual(family["omission_directions"], {"higher": 7, "lower": 1})
        self.assertEqual(family["equal_group_omission_directions"], {"higher": 4, "lower": 4})

    def test_omitting_sole_group_withholds_comparison(self):
        q = questions(gallery("z", "11"), gallery("a", "0"), families={"g": {"z": [[1, 2]]}})["a"]
        trial = q["all"]["families"]["g"]["omissions"]["z"][0]
        self.assertIsNone(trial["contrast"])
        self.assertIsNone(trial["equal_group_contrast"])
        self.assertEqual(trial["equal_group_rates"]["groups"], 0)
        self.assertIsNone(trial["equal_group_rates"]["bounds"])
        self.assertEqual(q["all"]["families"]["g"]["omission_directions"], {"undefined": 2})

    def test_contiguous_thirds_preserve_original_order_and_show_reversal(self):
        result = analyze(*inputs(gallery("z", "11000"), gallery("a", "11100", labels="kppkk")))
        self.assertEqual(result["thirds"]["a"], [[1, 2], [3], [4, 5]])
        q = result["questions"]["a"]
        checks = q["all"]["thirds"]
        self.assertEqual(checks["concentration"]["a"]["largest_share_of_present"], 2 / 3)
        self.assertTrue(checks["omissions"]["a"][0]["contrast"]["reversal"])
        subset = q["subset"]["thirds"]["omissions"]["a"]
        self.assertEqual([r["omit_one_of"] for r in subset], [[[1]], [[4, 5]]])

    def test_equal_rates_despite_different_exact_weight_sums(self):
        groups = [list(range(i, i + 10)) for i in (1, 11, 21)]
        q = questions(gallery("z", "1000000000" "1100000000" "1110000000"), gallery("a", "10000"),
                      families={"g": {"z": groups}})["a"]
        self.assertEqual(q["all"]["families"]["g"]["contrast"]["direction"], "equal")
        self.assertEqual(q["standardized"]["contrast"]["direction"], "equal")

    def test_exceptions_spread_across_order_and_challenge_uses_adverse_gap(self):
        q = questions(gallery("z", "111111000?"), gallery("a", "1000100100"))["a"]["all"]
        challenge = q["challenge"]
        self.assertEqual(challenge["exceptions"]["z"], dict(code="0", count=3, examples=[7, 9]))
        self.assertEqual(challenge["exceptions"]["a"], dict(code="1", count=3, examples=[1, 8]))
        self.assertEqual(challenge["min_changes_to_erase"], 3)
        self.assertEqual(challenge["min_changes_to_allow_reversal"], 4)

    def test_challenge_matches_enumerated_answer_changes(self):
        for left, right in [("111?", "00u"), ("0", "111"), ("1110", "00?"), ("11", "000")]:
            high, low = sorted([left, right], key=lambda s: Fraction(s.count("1"), len(s)), reverse=True)
            p, a = high.count("1"), low.count("0")
            costs = [(i + j, Fraction(p - i, len(high)) + Fraction(a - j, len(low)) - 1)
                     for i, j in product(range(p + 1), range(a + 1))]
            q = questions(gallery("z", left), gallery("a", right))["a+b"]["all"]
            self.assertEqual(q["challenge"]["min_changes_to_erase"], min(k for k, d in costs if d <= 0))
            self.assertEqual(q["challenge"]["min_changes_to_allow_reversal"], min(k for k, d in costs if d < 0))
