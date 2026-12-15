"""Synthetic position-level checks for D44, D135 and D148–152."""

from copy import deepcopy
from fractions import Fraction
from itertools import combinations_with_replacement, product
import json
import unittest

from runway_core.gallery.relationships import analyze


def _gallery(*patterns, name="g"):
    rows = [dict(number=i, lower="form", tests=dict(a=a, b=b), conflicts=[], regions={})
            for i, (a, b) in enumerate(patterns, 1)]
    return dict(id=name, rows=rows)


def _analyze(gallery):
    return analyze(dict(features=["a", "b"], galleries=[gallery]),
                   dict(pairs=[["a", "b"]]))["galleries"][0]["pairs"][0]


def _completions(patterns):
    """Exhaust every compatible row assignment independently of the implementation."""
    choices = []
    for a, b in patterns:
        choices.append([x + y for x in "01" for y in "01"
                        if a in (x, "?") and b in (y, "?")])
    for assignment in product(*choices):
        both, first, second, neither = (assignment.count(x) for x in ("11", "10", "01", "00"))
        yes = Fraction(both, both + first) if both + first else None
        no = Fraction(second, second + neither) if second + neither else None
        difference = yes - no if yes is not None and no is not None else None
        yield dict(given_present=yes, given_absent=no, difference=difference,
                   cells=dict(both=both, first_only=first, second_only=second, neither=neither))


class Relationships(unittest.TestCase):
    def test_four_cells_marginals_and_direction(self):
        g = _gallery("11", "11", "10", "01", "01", "00", "00", "00")
        result = analyze(dict(features=["b", "a"], galleries=[g]),
                         dict(pairs=[["a", "b"], ["b", "a"]]))
        ab, ba = result["galleries"][0]["pairs"]
        self.assertEqual((ab["first"], ab["second"]), ("a", "b"))
        self.assertEqual(ab["cells"], dict(both=2, first_only=1, second_only=2, neither=3))
        self.assertEqual(ab["evidence"]["cells"],
                         dict(both=[1, 2], first_only=[3], second_only=[4, 5], neither=[6, 7, 8]))
        self.assertEqual(ba["cells"]["first_only"], 2)
        self.assertEqual(ab["joint_share"], 2 / 8)
        self.assertEqual(ab["marginals"]["first"]["minimum"], 3 / 8)
        self.assertEqual(ab["marginals"]["second"]["maximum"], 4 / 8)
        rates = ab["second_given_first"]
        self.assertEqual(rates["given_present"]["resolved_share"], 2 / 3)
        self.assertEqual(rates["given_absent"]["resolved_share"], 2 / 5)
        self.assertEqual(rates["resolved_difference"], 4 / 15)
        self.assertEqual(ba["second_given_first"]["resolved_difference"], 1 / 4)

    def test_joint_negatives_can_leave_cells_open(self):
        item = _analyze(_gallery("11", "1x", "0u", "?0", "u1", "x?", "00", "10"))
        self.assertEqual((item["classified"], item["cell_unresolved"]), (3, 5))
        self.assertEqual(item["both_observable"], 4)
        self.assertEqual(item["cell_coverage"], 3 / 8)
        joint = item["joint"]
        self.assertEqual((joint["present"], joint["absent"], joint["unresolved"]), (1, 4, 3))
        self.assertEqual((joint["minimum"], joint["maximum"], joint["resolved_share"]),
                         (1 / 8, 4 / 8, 1 / 5))
        self.assertIsNone(item["joint_share"])
        self.assertEqual(item["evidence"]["joint_absent"], [3, 4, 7, 8])
        self.assertEqual(item["evidence"]["joint_unresolved"], [2, 5, 6])
        for margin in item["marginals"].values():
            self.assertEqual((margin["competing"], margin["insufficient"], margin["unexamined"]),
                             (1, 1, 1))
            self.assertEqual((margin["eligible"], margin["observable"], margin["resolved"]), (8, 6, 5))
        contrast = item["second_given_first"]
        self.assertEqual(contrast["conditioning_unknown"], 3)
        self.assertEqual(contrast["given_unknown"]["present"], 1)
        self.assertEqual(contrast["given_present"]["eligible"], 3)
        self.assertEqual(contrast["given_present"]["minimum"], 1 / 3)
        self.assertEqual(contrast["given_present"]["maximum"], 2 / 3)
        self.assertEqual(contrast["given_absent"]["unexamined"], 1)
        self.assertEqual(contrast["resolved_difference"], 1 / 2)

    def test_disputes_reopen_negatives_and_regional_positives(self):
        g = _gallery("11", "00", "10", "11")
        for row in g["rows"]:
            row["regions"] = {f: ["arm"] for f, code in row["tests"].items() if code == "1"}
        g["rows"][0]["conflicts"] = ["a"]
        g["rows"][1]["conflicts"] = ["b"]
        g["rows"][2]["conflicts"] = ["b"]
        item = _analyze(g)
        self.assertEqual(item["evidence"]["cells"]["both"], [4])
        self.assertEqual(item["evidence"]["joint_absent"], [2])
        self.assertEqual(item["evidence"]["joint_unresolved"], [1, 3])
        self.assertEqual(item["evidence"]["unclassified"][2],
                         dict(number=3, first="1", second="0", joint="?", conflicts=["b"]))
        self.assertEqual(item["marginals"]["second"]["disputed"], 2)
        self.assertEqual(item["regional"]["by_region"], {"arm": [4]})
        self.assertEqual(item["second_given_first"]["conditioning_unknown"], 1)

    def test_region_evidence_is_local_and_cannot_multiply_positions(self):
        g = _gallery("11", "11", "11", "11", "11", "11", "01", "1?")
        rows = g["rows"]
        rows[0]["regions"] = dict(a=["neck", "wrist"], b=["wrist", "neck", "waist"])
        rows[1]["regions"] = dict(a=["waist"], b=["wrist"])
        rows[2]["regions"] = dict(b=["waist"])
        del rows[3]["regions"]
        rows[4]["regions"] = dict(a=["whole", "unspecified"], b=["whole", "unspecified"])
        rows[5]["regions"] = dict(a=["neck"], b=["neck"])
        item = _analyze(g)
        r = item["regional"]
        self.assertEqual(r["shared"], [1, 6])
        self.assertEqual(r["by_region"], {"neck": [1, 6], "wrist": [1]})
        self.assertEqual(r["disjoint_labels"], [2])
        self.assertEqual(r["missing_locations"], [3, 4, 5])
        self.assertEqual((r["localized_both"], r["shared_label_share"]), (3, 2 / 3))
        self.assertEqual((r["joint"]["minimum"], r["joint"]["maximum"]), (2 / 8, 7 / 8))
        self.assertEqual(r["among_both"]["eligible"], item["cells"]["both"])
        self.assertEqual(r["among_both"]["unresolved"], 4)

    def test_missing_locations_do_not_make_negatives(self):
        item = _analyze(_gallery("11", "11"))
        regional = item["regional"]
        self.assertEqual((regional["joint"]["absent"], regional["joint"]["unresolved"]), (0, 2))
        self.assertIsNone(regional["shared_label_share"])
        self.assertIsNone(regional["joint"]["resolved_share"])
        none = _analyze(_gallery("x0", "01"))
        self.assertEqual(none["joint_share"], 0)
        self.assertIsNone(none["regional"]["among_both"]["minimum"])

    def test_difference_not_subtraction_of_separately_extreme_shares(self):
        attainable = _analyze(_gallery("11", "00", "??"))["second_given_first"]["attainable"]
        self.assertEqual(attainable["given_present"]["minimum"], 1 / 2)
        self.assertEqual(attainable["given_absent"]["maximum"], 1 / 2)
        difference = attainable["difference"]
        self.assertEqual((difference["minimum"], difference["maximum"]), (1 / 2, 1))
        self.assertFalse(difference["undefined_possible"])

    def test_empty_and_contingent_opportunities(self):
        rates = _analyze(_gallery("11", "10"))["second_given_first"]
        self.assertIsNone(rates["given_absent"]["minimum"])
        self.assertIsNone(rates["given_absent"]["coverage"])
        self.assertIsNone(rates["resolved_difference"])
        self.assertIsNone(rates["attainable"]["difference"]["minimum"])
        single = _analyze(_gallery("?1"))["second_given_first"]["attainable"]
        for name in ("given_present", "given_absent"):
            self.assertEqual(single[name], dict(minimum=1, maximum=1, undefined_possible=True))
        self.assertIsNone(single["difference"]["maximum"])
        self.assertTrue(single["difference"]["undefined_possible"])
        some = _analyze(_gallery("11", "?0"))["second_given_first"]["attainable"]
        self.assertEqual((some["difference"]["minimum"], some["difference"]["maximum"]), (1, 1))
        self.assertTrue(some["difference"]["undefined_possible"])

    def test_constant_response_is_a_defined_descriptive_zero(self):
        item = _analyze(_gallery("11", "01", "?1"))
        self.assertEqual(item["constant_among_classified"], ["b"])
        rates = item["second_given_first"]
        self.assertEqual(rates["resolved_difference"], 0)
        difference = rates["attainable"]["difference"]
        self.assertEqual((difference["minimum"], difference["maximum"]), (0, 0))
        self.assertFalse(difference["undefined_possible"])

    def test_exact_extrema_and_witnesses_against_all_small_tables(self):
        patterns = ["".join(pair) for pair in product("10?", repeat=2)]
        for size in range(1, 5):
            for rows in combinations_with_replacement(patterns, size):
                with self.subTest(rows=rows):
                    possible = list(_completions(rows))
                    actual = _analyze(_gallery(*rows))["second_given_first"]["attainable"]
                    for name in ("given_present", "given_absent", "difference"):
                        values = {table[name] for table in possible}
                        self.assertEqual(actual[name]["undefined_possible"], None in values)
                        values.discard(None)
                        for key, function in (("minimum", min), ("maximum", max)):
                            endpoint = function(values) if values else None
                            expected = float(endpoint) if values else None
                            self.assertEqual(actual[name][key], expected)
                            if name == "difference":
                                witnesses = [t["cells"] for t in possible if t[name] == endpoint]
                                witness = actual[name][key + "_cells"]
                                self.assertIn(witness, witnesses if values else [None])

    def test_many_unexamined_positions(self):
        item = _analyze(_gallery(*(["ux"] * 1000)))
        self.assertEqual(item["joint"]["unresolved"], 1000)
        difference = item["second_given_first"]["attainable"]["difference"]
        self.assertEqual((difference["minimum"], difference["maximum"]), (-1, 1))
        self.assertTrue(difference["undefined_possible"])

    def test_order_replay_json_and_empty_plan(self):
        data = dict(features=["a", "b"], galleries=[_gallery("11", name="z"), _gallery("00")])
        plan = dict(pairs=[["a", "b"]])
        original = deepcopy((data, plan))
        output = analyze(data, plan)
        self.assertEqual([g["id"] for g in output["galleries"]], ["z", "g"])
        self.assertEqual([g["pairs"][0]["joint_share"] for g in output["galleries"]], [1, 0])
        self.assertEqual(output, json.loads(json.dumps(analyze(data, plan), allow_nan=False)))
        self.assertEqual((data, plan), original)
        self.assertEqual([g["pairs"] for g in analyze(data, dict(pairs=[]))["galleries"]], [[], []])

    def test_bad_readings_and_missing_positions_fail(self):
        for tests in ({"a": "1"}, {"a": "0", "b": ""}, {"a": "x", "b": None}):
            with self.subTest(tests=tests), self.assertRaises(ValueError):
                g = _gallery("00")
                g["rows"][0]["tests"] = tests
                _analyze(g)
        g = _gallery("00", "10")
        g["rows"].pop(0)
        with self.assertRaises(ValueError):
            _analyze(g)

    def test_unusable_pairs_and_region_lists(self):
        data = dict(features=["a", "b"], galleries=[_gallery("11")])
        for pairs in ([["a", "a"]], [["a", "b"], ["a", "b"]], [["b", "c"]], ["ab"]):
            with self.subTest(pairs=pairs), self.assertRaises(ValueError):
                analyze(data, dict(pairs=pairs))
        g = data["galleries"][0]
        g["rows"][0]["regions"] = dict(a="neck", b=["neck"])
        with self.assertRaises(ValueError):
            _analyze(g)
