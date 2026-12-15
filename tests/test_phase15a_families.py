"""Synthetic tests of visible profile recurrence and hypothetical membership."""

import copy
import json
import unittest
from itertools import combinations, product

from runway_core.gallery.families import analyze


def packet(*strings, scenarios=None, limit=10):
    features = list("abcdef"[:len(strings[0])])
    rows = [dict(number=i, tests=dict(zip(features, values)), conflicts=[], regions={},
                 lower="unspecified") for i, values in enumerate(strings, 1)]
    return (dict(features=features, galleries=[dict(id="g", rows=rows)]),
            dict(pairs=[], families=scenarios or {}, subset="subset", windows=[3, 5],
                 intervals={}, limit=limit))


def gallery(*args, **kwargs):
    return analyze(*packet(*args, **kwargs))["galleries"][0]


class PairScreenTests(unittest.TestCase):
    def test_repeated_visible_profile_never_assigns_a_group(self):
        result = gallery("1100", "1100", "1000")
        self.assertEqual(result["automatic"]["by_outcome"]["profile_repeat"], [[1, 2]])
        pair = result["comparisons"][0]
        self.assertEqual(pair["shared_positive"], ["a", "b"])
        self.assertEqual(pair["shared_no_cue"], ["c", "d"])
        self.assertEqual(pair["distinguishing"], ["b"])
        self.assertEqual(pair["jaccard"], 1)
        self.assertEqual(result["supplied_scenarios"], {})
        self.assertEqual(result["alternatives"], [])

    def test_contrast_direction_and_positive_union(self):
        pair = gallery("11100", "11010")["comparisons"][0]
        self.assertEqual(pair["outcome"], "possible_variant")
        self.assertEqual(pair["shared_positive"], ["a", "b"])
        self.assertEqual(pair["changed"], {"c": dict(visible=[1], no_cue=[2]),
                                           "d": dict(visible=[2], no_cue=[1])})
        self.assertEqual(pair["union"], 4)
        self.assertEqual(pair["jaccard"], 0.5)
        self.assertEqual(pair["coverage"], 1)

    def test_abstains_on_sparse_perfect_overlap_and_empty_union(self):
        for values, score in (("11x?u", 1), ("10000", 1), ("00000", None), ("u?xx?", None)):
            with self.subTest(values=values):
                result = gallery(values, values)
                pair = result["comparisons"][0]
                self.assertEqual(pair["jaccard"], score)
                self.assertEqual(pair["outcome"], "insufficient")
                if score is None:
                    self.assertIsNone(result["profiles"]["diversity"])

    def test_disagreement_reopens_a_placement_and_a_negative(self):
        data, plan = packet("111000", "110000")
        first, second = data["galleries"][0]["rows"]
        first.update(regions={"c": ["hem"]}, conflicts=["c"])
        second["conflicts"] = ["d"]
        result = analyze(data, plan)["galleries"][0]
        pair = result["comparisons"][0]
        self.assertEqual(pair["outcome"], "partial_match")
        self.assertEqual(pair["changed"], {})
        self.assertEqual(pair["unresolved"], {"c": [1], "d": [2]})
        self.assertEqual(pair["assessed"], 4)
        self.assertEqual(pair["jaccard"], 1)
        self.assertEqual(pair["conservative_overlap"], 0.5)
        self.assertEqual(result["evidence"]["c"]["conflicts"], [1])
        self.assertEqual(result["evidence"]["c"]["regions"], {})
        self.assertEqual(result["profiles"]["incomplete"], [1, 2])

    def test_unknown_is_not_a_visible_difference(self):
        result = gallery("1111", "110?")
        pair = result["comparisons"][0]
        self.assertEqual(pair["outcome"], "possible_variant")
        self.assertEqual(pair["unresolved"], {"d": [2]})
        self.assertEqual(list(pair["changed"]), ["c"])
        self.assertEqual(pair["jaccard"], 2 / 3)
        self.assertEqual(pair["conservative_overlap"], 0.5)
        self.assertEqual(result["profiles"]["incomplete"], [2])

    def test_unseen_placement_cannot_erase_visible_counterevidence(self):
        weak = gallery("1100", "101?")["comparisons"][0]
        self.assertEqual(weak["optimistic_overlap"], 1 / 3)
        self.assertEqual(weak["outcome"], "weak_overlap")
        open_pair = gallery("1101", "101?")["comparisons"][0]
        self.assertEqual(open_pair["optimistic_overlap"], 0.5)
        self.assertEqual(open_pair["outcome"], "insufficient")

    def test_disjoint_reported_locations_weaken_a_match(self):
        data, plan = packet("1111", "1111")
        first, second = data["galleries"][0]["rows"]
        first["regions"] = {"a": ["neck"], "b": ["arm", "torso"], "c": ["waist"]}
        second["regions"] = {"a": ["ankle"], "b": ["arm"]}
        pair = analyze(data, plan)["galleries"][0]["comparisons"][0]
        self.assertEqual(pair["jaccard"], 1)
        self.assertEqual(pair["outcome"], "possible_variant")
        self.assertEqual(pair["anchors"], ["b", "c", "d"])
        self.assertEqual(pair["shared_regions"], {"b": ["arm"]})
        self.assertEqual(pair["different_regions"]["a"], [["neck"], ["ankle"]])
        self.assertEqual(pair["regions_uncompared"], ["c", "d"])
        self.assertEqual(pair["conservative_overlap"], 0.75)

    def test_all_five_states_under_pairwise_comparison(self):
        # Independently enumerate the two-feature state space, including pairs
        # with no jointly assessable evidence and no visible positives.
        inputs = ["".join(seq) for seq in product("10?xu", repeat=2)]
        result = gallery(*inputs, limit=300)
        self.assertEqual(len(result["comparisons"]), 300)
        for pair, (a, b) in zip(result["comparisons"], combinations(inputs, 2)):
            common = [(x, y) for x, y in zip(a, b) if x in "01" and y in "01"]
            union = sum("1" in p for p in common)
            shared = common.count(("1", "1"))
            self.assertEqual(pair["assessed"], len(common))
            self.assertEqual(pair["coverage"], len(common) / 2)
            self.assertEqual(pair["jaccard"], shared / union if union else None)
            self.assertEqual(set(pair["unresolved"]), {k for k, x, y in zip("ab", a, b)
                                                       if x not in "01" or y not in "01"})
        self.assertEqual(result["evidence"]["a"]["states"]["u"], [21, 22, 23, 24, 25])

    def test_single_position_preserved(self):
        result = gallery("ux")
        self.assertEqual(result["positions"], 1)
        self.assertEqual(result["automatic"]["pair_count"], 0)
        self.assertEqual(result["comparisons"], [])
        self.assertEqual(result["profiles"]["incomplete"], [1])


class ScenarioTests(unittest.TestCase):
    def test_no_transitive_merge_even_in_supplied_group(self):
        result = gallery("1100", "1111", "0011", scenarios={"one": {"g": [[1, 2, 3]]}})
        self.assertEqual(result["automatic"]["by_outcome"]["possible_variant"], [[1, 2], [2, 3]])
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertEqual(group["weak_pairs"], [[1, 3]])
        self.assertFalse(group["common_core_screen"])
        self.assertEqual(group["contested_positions"], [1, 2, 3])

    def test_pairwise_pass_still_requires_common_group_landmarks(self):
        result = gallery("1110", "1101", "1011", scenarios={"one": {"g": [[3, 2, 1]]}})
        self.assertEqual(result["automatic"]["counts"]["possible_variant"], 3)
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertEqual(group["anchors"], ["a"])
        self.assertFalse(group["common_core_screen"])
        self.assertEqual(group["contested_positions"], [1, 2, 3])

    def test_tied_and_stronger_outsiders_remain_competitors(self):
        result = gallery("110", "111", "110", "110", limit=1,
                         scenarios={"one": {"g": [[1, 2]]}})
        self.assertEqual(result["automatic"]["counts"]["profile_repeat"], 3)
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertEqual(group["positions"], [1, 2])
        self.assertEqual(group["rivals"][0]["closest_outside"], [[1, 3], [1, 4]])
        self.assertEqual(group["contested_positions"], [1, 2])
        self.assertEqual(len(result["comparisons"]), 5)

    def test_variant_distribution_scope_and_missingness(self):
        result = gallery("110", "111", "110", "11x", "000",
                         scenarios={"one": {"g": [[1, 2, 3, 4]]}})
        self.assertEqual(result["profiles"]["no_visible_cues"], [5])
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertEqual(group["unresolved"], {"c": [4]})
        self.assertEqual(group["changed"]["c"], dict(visible=[2], no_cue=[1, 3]))
        self.assertEqual(group["open_pairs"], [[1, 4], [2, 4], [3, 4]])
        profiles = group["profiles"]
        self.assertEqual(profiles["contributors"], 3)
        self.assertEqual(profiles["incomplete"], [4])
        self.assertEqual(profiles["variants"][0]["positions"], [1, 3])
        self.assertEqual(profiles["diversity"]["richness"], 2)
        self.assertAlmostEqual(profiles["diversity"]["simpson_concentration"], 5 / 9)
        self.assertEqual(profiles["profile_lost_if_removed"], [2])
        self.assertEqual(profiles["recurrence_lost_if_removed"], [1, 3])

    def test_common_observable_scope_preserves_variants_without_filling_gaps(self):
        result = gallery("110?x", "1101u", "111x1", scenarios={"one": {"g": [[1, 2, 3]]}})
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertIsNone(group["profiles"]["diversity"])
        self.assertEqual(group["profiles"]["incomplete"], [1, 2, 3])
        matched = group["joint_profiles"]
        self.assertEqual(matched["features"], ["a", "b", "c"])
        self.assertEqual(matched["contributors"], 3)
        self.assertEqual([v["positions"] for v in matched["variants"]], [[1, 2], [3]])
        unknown = gallery("1x", "u1", scenarios={"one": {"g": [[1, 2]]}})
        self.assertIsNone(unknown["supplied_scenarios"]["one"]["groups"][0]["joint_profiles"])

    def test_missing_region_on_third_member_preserves_witnessed_contrast(self):
        data, plan = packet("111", "111", "111", scenarios={"one": {"g": [[1, 2, 3]]}})
        first, second, _ = data["galleries"][0]["rows"]
        first["regions"] = {"a": ["waist"], "b": ["hand", "arm"]}
        second["regions"] = {"a": ["neck"], "b": ["arm"]}
        result = analyze(data, plan)["galleries"][0]
        group = result["supplied_scenarios"]["one"]["groups"][0]
        self.assertEqual(group["different_regions"]["a"], [["waist"], ["neck"], None])
        self.assertNotIn("a", group["anchors"])
        self.assertIn("b", group["anchors"])
        self.assertNotIn("b", group["shared_regions"])
        self.assertEqual(result["evidence"]["b"]["regions"], {"arm": [1, 2], "hand": [1]})

    def test_split_merge_reassignment_and_unspecified_gallery(self):
        data, plan = packet("110", "110", "111", "101", scenarios={
            "separate": {}, "first": {"g": [[1, 2], [3, 4]]}, "second": {"g": [[1, 2, 3]]}})
        data["galleries"].append(dict(id="other", rows=copy.deepcopy(data["galleries"][0]["rows"][:2])))
        first, other = analyze(data, plan)["galleries"]
        self.assertEqual([first["id"], other["id"]], ["g", "other"])
        self.assertEqual(other["automatic"]["pair_count"], 1)
        self.assertEqual(other["supplied_scenarios"]["first"]["groups"], [])
        self.assertEqual(other["supplied_scenarios"]["first"]["ungrouped"], [1, 2])
        changed, removed, _ = first["alternatives"]
        self.assertEqual(changed, dict(first="first", second="second", split_pairs=[[3, 4]],
                                       merged_pairs=[[1, 3], [2, 3]], unit_count_change=0,
                                       contested_positions=[1, 2, 3, 4]))
        self.assertEqual(removed["unit_count_change"], 2)
        self.assertEqual(first["positions"], 4)

    def test_deterministic_detached_json_and_no_change_to_weighting_plan(self):
        data, plan = packet("1100", "1100", "111?", scenarios={"one": {"g": [[2, 1]]}})
        snapshot = copy.deepcopy((data, plan))
        first = analyze(data, plan)
        self.assertEqual((data, plan), snapshot)
        self.assertEqual(first, json.loads(json.dumps(first, allow_nan=False)))
        self.assertEqual(first, analyze(data, plan))
        first["galleries"][0]["supplied_scenarios"]["one"]["groups"][0]["positions"].clear()
        self.assertEqual((data, plan), snapshot)
        self.assertEqual(gallery("1100", "1100", "111?")["automatic"],
                         analyze(data, plan)["galleries"][0]["automatic"])

    def test_reject_unusable_states_and_missing_positions(self):
        for strings in (("11", "1z"), ("11", "1")):
            with self.assertRaises(ValueError):
                gallery(*strings)
        for groups in ([[1, 3]], [[1, 2], [2, 1]]):
            with self.assertRaises(ValueError):
                gallery("11", "11", scenarios={"bad": {"g": groups}})
