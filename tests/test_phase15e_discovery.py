"""Synthetic gallery screens. No reviewed data, media, or work database."""

from copy import deepcopy
from itertools import combinations, combinations_with_replacement, product
import json
import unittest

from runway_core.gallery.discovery import analyze


def data(*galleries):
    """Each gallery is (id, feature -> position codes)."""
    result = dict(features=list(galleries[0][1]), galleries=[])
    for name, columns in galleries:
        rows = []
        for i, values in enumerate(zip(*columns.values()), 1):
            rows.append(dict(number=i, lower="one" if i % 2 else "other", conflicts=[],
                             tests=dict(zip(columns, values)), regions={}))
        result["galleries"].append(dict(id=name, rows=rows))
    return result


def plan(*pairs, limit=5, families=None):
    return dict(pairs=[list(p) for p in pairs], families=families or {}, limit=limit,
                windows=[1, 9], intervals={}, subset="one")


def single(*cells):
    return data(("g", dict(a="".join(c[0] for c in cells), b="".join(c[1] for c in cells))))


def trial(result, key="a+b", gallery="g"):
    return result["findings"][key]["galleries"][gallery]


class Discovery(unittest.TestCase):
    def test_complete_screen_and_directed_requests_survive_limit(self):
        packet = data(("g", dict(d="0000", c="0000", a="1110", b="1110")))
        request = plan("dc", "cd", "bc", limit=1)
        result = analyze(packet, request)
        self.assertEqual(result["search"]["pairs_per_gallery"], 6)
        self.assertEqual(result["search"]["trials"], 6)
        self.assertEqual(result["search"]["outcomes"]["g"], dict(recurrent=1, no_contrast=5))
        self.assertEqual(result["search"]["requested_pairs"], request["pairs"])
        ledger = result["search"]["ledger"]
        self.assertEqual(set(ledger), {"+".join(x) for x in combinations("abcd", 2)})
        self.assertFalse(ledger["a+b"]["requested"])
        self.assertTrue(ledger["c+d"]["requested"])
        self.assertEqual(ledger["a+d"]["galleries"]["g"]["outcome"], "no_contrast")
        self.assertEqual(result["ranked"]["by_gallery"]["g"], ["a+b"])
        for name in ("shared", "shared_directions", "differences"):
            self.assertEqual(result["ranked"][name], [])
        self.assertIsNone(result["findings"]["a+b"]["comparison"])
        self.assertEqual(set(result["findings"]), {"a+b", "b+c", "c+d"})
        self.assertEqual(result["findings"]["c+d"]["requested_as"], [["d", "c"], ["c", "d"]])
        self.assertEqual(trial(result, "c+d")["contrary"], [1, 2, 3, 4])

    def test_conflict_reopens_only_the_disputed_cue_and_keeps_gaps(self):
        packet = single("11", "10", "01", "00", "1?", "x0", "u1", "11", "01", "00")
        for i in (8, 9, 10):
            packet["galleries"][0]["rows"][i - 1]["conflicts"] = ["a"]
        result = analyze(packet, plan("ba"))
        t = trial(result)
        self.assertEqual(t["support"], [1])
        self.assertEqual(t["contrary"], [2, 3, 4, 6, 10])
        self.assertEqual(t["unresolved"], [5, 7, 8, 9])
        self.assertEqual(t["disputed"], [8, 9, 10])
        self.assertEqual(t["left_only"], [2])
        self.assertEqual(t["right_only"], [3])
        self.assertEqual(t["neither"], [4])
        self.assertEqual(t["complete"], 4)
        self.assertEqual(t["incomplete"], [5, 6, 7, 8, 9, 10])
        self.assertEqual(t["joint"]["bounds"], [.1, .5])
        self.assertEqual(t["joint"]["coverage"], .6)
        self.assertEqual(t["joint"]["resolved_share"], 1 / 6)
        self.assertEqual(t["joint_before_reopening"]["bounds"], [.2, .4])
        a, b = (result["marginals"]["g"][f] for f in "ab")
        self.assertEqual(a["bounds"], [.3, .8])
        self.assertEqual(a["as_recorded"]["x"], [6])
        self.assertEqual(a["as_recorded"]["u"], [7])
        self.assertEqual(b["as_recorded"]["?"], [5])
        self.assertEqual(b["bounds"], [.5, .6])
        self.assertEqual(result["findings"]["a+b"]["review_reasons"][:2],
                         ["possible_recurrence", "disputed_readings"])

    def test_conditional_context_uses_jointly_classified_positions(self):
        t = trial(analyze(single("11", "11", "01", "00", "00", "u0"), plan("ba")))
        self.assertEqual(t["right_given_left_on_complete"],
                         dict(with_n=2, with_share=1, without_n=3, without_share=1 / 3))
        self.assertEqual(t["left_given_right_on_complete"],
                         dict(with_n=3, with_share=2 / 3, without_n=2, without_share=0))
        self.assertEqual(t["joint"]["eligible"], 6)
        self.assertEqual(t["complete"], 5)
        self.assertEqual(t["left_only"], [])
        self.assertEqual(t["right_only"], [3])

    def test_recurring_constant_is_not_a_direction(self):
        result = analyze(data(("z", dict(a="111", b="111")),
                              ("a", dict(a="111", b="11?"))), plan())
        self.assertEqual(result["ranked"]["shared"], ["a+b"])
        self.assertEqual(result["ranked"]["shared_directions"], [])
        self.assertEqual(result["ranked"]["differences"], [])
        self.assertIsNone(result["inference"])
        t = trial(result, gallery="a")
        self.assertEqual(t["outcome"], "recurrent")
        self.assertEqual(t["constants_on_complete"], ["a", "b"])
        self.assertIsNone(t["right_given_left_on_complete"]["without_share"])
        self.assertEqual(t["overlap_minus_product"]["direction"], "no_contrast")
        self.assertEqual(result["findings"]["a+b"]["comparison"]["direction"], "unresolved")

    def test_no_support_distinguishes_complete_negative_and_no_opportunity_to_contrast(self):
        for rows, outcome in [
            (("10", "01"), "no_overlap"),
            (("00", "10"), "no_contrast"),
            (("x0", "0u"), "ruled_out_with_incomplete_margins"),
            (("1?", "u1"), "unresolved_presence"),
        ]:
            with self.subTest(rows=rows):
                result = analyze(single(*rows), plan("ab"))
                self.assertEqual(trial(result)["outcome"], outcome)
                self.assertEqual(result["ranked"]["by_gallery"]["g"], [])
                self.assertEqual(result["search"]["ledger"]["a+b"]["galleries"]["g"]["outcome"],
                                 outcome)
        result = analyze(single("xu"), plan())
        t = trial(result)
        self.assertEqual(t["joint"]["bounds"], [0, 1])
        self.assertIsNone(t["joint"]["resolved_share"])
        self.assertEqual(t["complete"], 0)
        self.assertEqual(t["constants_on_complete"], [])
        self.assertIsNone(t["right_given_left_on_complete"]["with_share"])
        self.assertEqual(result["review"], ["a+b"])

    def test_two_galleries_keep_denominators_order_and_exceptions(self):
        first = ("z", dict(a="1100", b="1100"))
        second = ("a", dict(a="11000000", b="1?000000"))
        result = analyze(data(first, second), plan())
        self.assertEqual(result["search"]["trials"], 2)
        self.assertEqual(result["search"]["gallery_order"], ["z", "a"])
        self.assertEqual(result["ranked"]["shared_directions"], ["a+b"])
        self.assertEqual(result["ranked"]["differences"], ["a+b"])
        self.assertEqual(trial(result, gallery="z")["support"], [1, 2])
        self.assertEqual(trial(result, gallery="a")["support"], [1])
        self.assertEqual(trial(result, gallery="a")["unresolved"], [2])
        comparison = result["findings"]["a+b"]["comparison"]
        self.assertEqual(comparison["bounds_pp"], [-37.5, -25])
        self.assertEqual(comparison["direction"], "lower")
        self.assertEqual(comparison["shared_direction"], "above_product")
        reversed_result = analyze(data(second, first), plan())
        comparison = reversed_result["findings"]["a+b"]["comparison"]
        self.assertEqual(comparison["bounds_pp"], [25, 37.5])
        self.assertEqual(comparison["direction"], "higher")

    def test_equal_margins_can_mask_opposite_overlap(self):
        result = analyze(data(("f", dict(a="1100", b="1100")),
                              ("s", dict(a="1100", b="0011"))), plan())
        comparison = result["findings"]["a+b"]["comparison"]
        self.assertTrue(comparison["opposite_directions"])
        self.assertFalse(comparison["observed_in_both"])
        self.assertEqual(comparison["bounds_pp"], [-50, -50])
        self.assertEqual(result["ranked"]["shared"], [])
        self.assertEqual(result["ranked"]["shared_directions"], [])
        self.assertEqual(trial(result, gallery="s")["left_only"], [1, 2])
        self.assertEqual(trial(result, gallery="s")["right_only"], [3, 4])

    def test_shared_shortfall_can_exist_without_joint_support(self):
        result = analyze(data(("f", dict(a="10", b="01")),
                              ("s", dict(a="1000", b="0100"))), plan())
        comparison = result["findings"]["a+b"]["comparison"]
        self.assertEqual(comparison["shared_direction"], "below_product")
        self.assertEqual(comparison["direction"], "equal")
        self.assertEqual(result["ranked"]["shared_directions"], ["a+b"])
        self.assertEqual(result["ranked"]["shared"], [])
        self.assertEqual(result["ranked"]["differences"], [])
        self.assertIn("check_missing_combination", result["findings"]["a+b"]["review_reasons"])

    def test_exact_product_differs_from_no_contrast_and_open_direction(self):
        packet = single("11", "00", "10", "01")
        t = trial(analyze(packet, plan()))
        self.assertEqual(t["overlap_minus_product"], dict(bounds_pp=[0, 0], direction="at_product"))
        # Opening the second cue in 01 leaves the joint unchanged but can raise
        # the descriptive gap by lowering its marginal frequency.
        packet["galleries"][0]["rows"][3]["conflicts"] = ["b"]
        result = analyze(packet, plan())
        t = trial(result)
        self.assertEqual(t["joint"]["bounds"], [.25, .25])
        self.assertEqual(t["overlap_minus_product"],
                         dict(bounds_pp=[0, 12.5], direction="unresolved"))
        self.assertIn("unresolved_overlap_direction", result["findings"]["a+b"]["review_reasons"])

    def test_crossing_or_touching_zero_is_inconclusive(self):
        for value, bounds in [("1?00", [-25, 0]), ("1??0", [-25, 25]), ("11?0", [0, 25])]:
            with self.subTest(value=value):
                result = analyze(data(("first", dict(a="1111", b="1100")),
                                      ("second", dict(a="1111", b=value))), plan())
                item = result["findings"]["a+b"]
                self.assertEqual(item["comparison"]["bounds_pp"], bounds)
                self.assertEqual(item["comparison"]["direction"], "unresolved")
                self.assertEqual(item["review_reasons"][0], "unresolved_gallery_difference")
                self.assertEqual(result["ranked"]["differences"], [])

    def test_review_selects_unresolved_pair_outside_frequency_rank(self):
        packet = data(("g", dict(a="11100", b="11100", c="00000", d="00001")))
        packet["galleries"][0]["rows"][4]["conflicts"] = ["c"]
        result = analyze(packet, plan(limit=1))
        self.assertEqual(result["ranked"]["by_gallery"]["g"], ["a+b"])
        self.assertEqual(result["review"], ["c+d"])
        self.assertEqual(trial(result, "c+d")["unresolved"], [5])
        self.assertEqual(set(result["findings"]), {"a+b", "c+d"})
        self.assertEqual(result["search"]["ledger"]["c+d"]["review_reason"], "possible_first_support")
        for reason in result["findings"]["c+d"]["review_reasons"]:
            self.assertTrue(result["selection"]["review_checks"][reason])

    def test_family_concentration_does_not_replace_position_counts(self):
        groups = dict(narrow=dict(g=[[1, 3]]), broad=dict(g=[[2, 1, 4]]), other={})
        result = analyze(single("11", "11", "00", "10"), plan(families=groups))
        t = trial(result)
        self.assertEqual(t["recurrence_in_one_group"], {"broad": [2, 1, 4]})
        self.assertEqual(t["joint"]["bounds"], [.5, .5])
        self.assertEqual(result["findings"]["a+b"]["review_reasons"],
                         ["recurrence_in_one_group", "single_one_sided_exception"])

    def test_selection_by_support_coverage_and_names_and_bounded_lists(self):
        packet = data(("g", dict(d="1100", c="1100", a="11?0", b="1100")),
                      ("h", dict(d="1000", c="0000", a="1000", b="1111")))
        result = analyze(packet, plan(limit=1))
        self.assertEqual(result["ranked"]["by_gallery"]["g"], ["b+c"])
        # The open a reading coincides with c=0, so a+c has the same exact
        # joint difference as b+c. Only the gallery frequency list uses coverage.
        self.assertEqual(result["ranked"]["differences"], ["a+c"])
        self.assertEqual(result["ranked"]["shared"], ["a+b"])
        self.assertEqual(result["ranked"]["shared_directions"], ["a+d"])
        self.assertEqual(len(result["review"]), 1)
        self.assertEqual(result["search"]["trials"], 12)

    def test_unresolved_overlap_bounds_match_all_binary_completions(self):
        # Exhaust every distinct four-row table over nine joint observation states.
        cells = ["".join(c) for c in product("10?", repeat=2)]
        for rows in combinations_with_replacement(cells, 4):
            chars = "".join(rows)
            possible = []
            for bits in product("10", repeat=chars.count("?")):
                free = iter(bits)
                filled = [next(free) if c == "?" else c for c in chars]
                x, y = filled[::2], filled[1::2]
                both = sum(a == b == "1" for a, b in zip(x, y))
                possible.append(100 * (both / 4 - x.count("1") * y.count("1") / 16))
            t = trial(analyze(single(*rows), plan("ab")))
            gap = t["overlap_minus_product"]
            self.assertEqual(gap["bounds_pp"], [min(possible), max(possible)], rows)
            self.assertEqual(gap["direction"] == "above_product", min(possible) > 0, rows)
            self.assertEqual(gap["direction"] == "below_product", max(possible) < 0, rows)

    def test_detached_deterministic_json(self):
        packet = data(("one", dict(x="x01", b="?10", a="u10")), ("two", dict(b="1", a="1", x="1")))
        request = plan("ba", families=dict(case=dict(one=[[1, 3]])))
        original = deepcopy((packet, request))
        result = analyze(packet, request)
        self.assertEqual(original, (packet, request))
        self.assertEqual(result, analyze(packet, request))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        result["search"]["requested_pairs"][0].reverse()
        result["selection"]["review_checks"].clear()
        self.assertEqual(original, (packet, request))
        self.assertTrue(analyze(packet, request)["selection"]["review_checks"])

    def test_missing_or_unusable_reading_cannot_be_a_negative(self):
        for bad in ("absent", 0, None, ""):
            packet = single("10")
            packet["galleries"][0]["rows"][0]["tests"]["a"] = bad
            with self.assertRaises(ValueError):
                analyze(packet, plan())
        packet = single("10")
        del packet["galleries"][0]["rows"][0]["tests"]["a"]
        with self.assertRaises(ValueError):
            analyze(packet, plan())
        for invalid in (plan("aa"), plan("xz"), plan(limit=0)):
            with self.assertRaises(ValueError):
                analyze(single("11"), invalid)
        with self.assertRaises(ValueError):
            analyze(data(("g", dict(a="", b=""))), plan())


if __name__ == "__main__":
    unittest.main()
