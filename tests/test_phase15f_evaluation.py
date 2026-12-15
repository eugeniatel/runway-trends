"""Synthetic gallery evaluation preparation. No files, photographs or reviewed records."""

from copy import deepcopy
import json
import unittest

from runway_core.gallery import evaluation


def example(*codes):
    rows = [dict(number=i, tests=dict(zip(["arc", "ray"], pair)),
                 lower="band" if i % 2 else "other", conflicts=[], regions={})
            for i, pair in enumerate(codes, 1)]
    data = dict(features=["arc", "ray"], galleries=[dict(id="Lyra", rows=rows)])
    plan = dict(pairs=[["arc", "ray"]], subset="band", families={},
                windows=[2, 8], intervals={}, limit=1)
    return data, plan


def reference(data, plan, *codes):
    return dict(synthetic=True, freeze_sha256=evaluation.analyze(data, plan)["sha256"],
                rows=[dict(gallery="Lyra", number=i, tests=dict(zip(data["features"], pair)))
                      for i, pair in enumerate(codes, 1)])


class Freeze(unittest.TestCase):
    def test_all_positions_and_both_directions_including_decisive_negatives(self):
        data, plan = example("11", "10", "0u", "1?", "1x", "u1", "11")
        data["galleries"][0]["rows"][-1]["conflicts"] = ["arc"]
        plan["pairs"].append(["ray", "arc"])
        freeze = evaluation.analyze(data, plan)
        self.assertEqual(freeze["status"], "unreviewed_development")
        self.assertEqual(freeze["exposure"]["status"], "exposed")
        self.assertEqual(freeze["exposure"]["independent_eligible"], 0)
        gallery, = freeze["galleries"]
        self.assertEqual(gallery["exposed_positions"], list(range(1, 8)))
        a, b = gallery["hypotheses"]
        self.assertEqual(a["features"], ["arc", "ray"])
        self.assertEqual(b["features"], ["ray", "arc"])
        self.assertEqual(a["positions"], {"1": [1], "0": [2, 3], "?": [4, 5, 6, 7]})
        self.assertEqual(a["positions"], b["positions"])
        self.assertEqual(a["coverage"], dict(eligible=7, examined_all=5, resolved_all=2,
                                             resolved=3, resolution_share=3 / 7))
        self.assertEqual(a["input_gaps"], dict(unexamined=[3, 6], competing=[4],
                                               insufficient=[5], disputed=[7]))
        self.assertEqual(a["given_first_visible"],
                         dict(positions=[1, 2, 4, 5], second_resolved=2, resolution_share=0.5))
        self.assertEqual(b["given_first_visible"]["positions"], [1, 6, 7])

    def test_overlapping_scenarios_link_only_their_own_gallery(self):
        data, plan = example("11", "00", "01", "10", "11", "11")
        data["galleries"].append(dict(id="Atria", rows=deepcopy(data["galleries"][0]["rows"])))
        plan["families"] = {"one": {"Lyra": [[3, 1], [6, 2]], "Atria": [[1, 6]]},
                            "two": {"Lyra": [[4, 3]]}}
        one, two = evaluation.analyze(data, plan)["galleries"]
        self.assertEqual(one["linked_blocks"], [[1, 3, 4], [2, 6]])
        self.assertEqual(two["linked_blocks"], [[1, 6]])
        self.assertEqual(one["hypotheses"][0]["coverage"]["eligible"], 6)

    def test_empty_plan_does_not_create_hypotheses_or_unseen_positions(self):
        data, plan = example("uu")
        plan["pairs"] = []
        freeze = evaluation.analyze(data, plan)
        self.assertEqual(freeze["galleries"][0]["hypotheses"], [])
        self.assertEqual(freeze["galleries"][0]["features"][0]["input_gaps"]["unexamined"], [1])
        self.assertEqual(freeze["galleries"][0]["exposed_positions"], [1])
        self.assertEqual(freeze["exposure"]["independent_eligible"], 0)

    def test_freeze_is_detached_json_and_reacts_to_changes_beyond_the_pair(self):
        data, plan = example("01")
        before = deepcopy((data, plan))
        freeze = evaluation.analyze(data, plan)
        self.assertEqual(evaluation.analyze(data, plan), json.loads(json.dumps(freeze, allow_nan=False)))
        self.assertEqual((data, plan), before)
        conditional = freeze["galleries"][0]["hypotheses"][0]["given_first_visible"]
        self.assertIsNone(conditional["resolution_share"])
        data["galleries"][0]["rows"][0]["regions"]["ray"] = ["edge"]
        self.assertNotEqual(evaluation.analyze(data, plan)["sha256"], freeze["sha256"])
        plan["windows"].append(10)
        self.assertEqual(freeze["plan"], before[1])
        self.assertNotEqual(evaluation.analyze(before[0], plan)["sha256"], freeze["sha256"])

    def test_missing_and_invalid_states_cannot_hide_behind_zero(self):
        for codes in ("0", "0z"):
            with self.subTest(codes=codes), self.assertRaises(ValueError):
                evaluation.analyze(*example(codes))


class SyntheticComparison(unittest.TestCase):
    def test_equal_totals_hide_displaced_positives(self):
        data, plan = example("11", "01", "11", "10")
        other = reference(data, plan, "10", "11", "11", "10")
        other["rows"].reverse()
        before = deepcopy((data, plan, other))
        report = evaluation.compare(data, plan, other)
        self.assertEqual(before, (data, plan, other))
        self.assertEqual(report, json.loads(json.dumps(report, allow_nan=False)))
        self.assertEqual(report["status"], "synthetic_rehearsal")
        score, = report["galleries"][0]["hypotheses"]
        self.assertEqual(score["outcomes"]["false_positive"], [1])
        self.assertEqual(score["outcomes"]["contradicted_negative"], [2])
        self.assertEqual(score["draft_minus_reference_count"], 0)
        self.assertEqual(score["errors"], 2)
        self.assertEqual(score["error_coverage"], 1)
        self.assertEqual(score["disagreement_among_resolved"], 0.5)
        self.assertEqual(score["recall"], 0.5)
        self.assertEqual(score["precision"], 0.5)

    def test_recall_includes_skips_withheld_positives_and_contradicted_negatives(self):
        data, plan = example("11", "u1", "1x", "11", "01", "0u")
        data["galleries"][0]["rows"][3]["conflicts"] = ["ray"]
        other = reference(data, plan, "11", "11", "11", "11", "11", "00")
        gallery, = evaluation.compare(data, plan, other)["galleries"]
        score, = gallery["hypotheses"]
        self.assertEqual(score["outcomes"]["unexamined_positive"], [2])
        self.assertEqual(score["outcomes"]["withheld_positive"], [3, 4])
        self.assertEqual(score["outcomes"]["contradicted_negative"], [5])
        self.assertEqual(score["known_positive_misses"], 4)
        self.assertEqual(score["recall"], 1 / 5)
        self.assertEqual(score["precision"], 1)
        self.assertIsNone(score["draft_minus_reference_count"])
        self.assertEqual(score["error_coverage"], 3 / 6)
        self.assertEqual(score["disagreement_among_resolved"], 1 / 3)
        self.assertEqual(gallery["features"][1]["outcomes"]["unexamined_negative"], [6])

    def test_partial_reference_does_not_establish_recall_or_transfer_between_galleries(self):
        data, plan = example("11", "10", "11")
        data["galleries"].append(dict(id="Mira", rows=deepcopy(data["galleries"][0]["rows"])))
        other = reference(data, plan, "11", "?1")
        left, right = evaluation.compare(data, plan, other)["galleries"]
        a, b = left["hypotheses"][0], right["hypotheses"][0]
        self.assertEqual(a["outcomes"]["unresolved_reference"], [2])
        self.assertEqual(a["outcomes"]["missing_reference"], [3])
        self.assertEqual(a["error_coverage"], 1 / 3)
        self.assertIsNone(a["recall"])
        self.assertIsNone(a["precision"])
        self.assertEqual(b["outcomes"]["missing_reference"], [1, 2, 3])
        self.assertEqual(b["error_coverage"], 0)
        self.assertIsNone(b["disagreement_among_resolved"])
        self.assertIsNone(b["recall"])

    def test_reference_gaps_preserve_reasons_without_forcing_answers(self):
        data, plan = example("10", "01", "11", "00")
        other = reference(data, plan, "u0", "x1", "1?", "1u")
        score = evaluation.compare(data, plan, other)["galleries"][0]["hypotheses"][0]
        self.assertEqual(score["reference_input_gaps"], dict(
            unexamined=[1, 4], insufficient=[2], competing=[3], disputed=[]))
        self.assertEqual(score["outcomes"]["matched_negative"], [1])
        self.assertEqual(score["outcomes"]["unresolved_reference"], [2, 3, 4])
        self.assertEqual(score["reference_resolved"], 1)
        self.assertIsNone(score["draft_minus_reference_count"])

    def test_all_negatives_have_no_precision_or_recall_estimate(self):
        data, plan = example("10")
        other = reference(data, plan, "01")
        gallery, = evaluation.compare(data, plan, other)["galleries"]
        score, = gallery["hypotheses"]
        self.assertIsNone(score["precision"])
        self.assertIsNone(score["recall"])
        self.assertEqual(score["errors"], 0)
        self.assertEqual([f["draft_minus_reference_count"] for f in gallery["features"]], [1, -1])

    def test_rejects_mismatched_freeze_undeclared_status_and_invalid_references(self):
        data, plan = example("11")
        other = reference(data, plan, "11")
        row, = other["rows"]
        invalid = [dict(other, synthetic=flag) for flag in (False, 1, None)]
        invalid.extend([dict(other, approved=True), dict(other, rows=[row, row])])
        for change in (dict(number=True), dict(number=2), dict(gallery="elsewhere"),
                       dict(tests={"arc": "0"}), dict(tests={"arc": "u", "ray": 1}),
                       dict(reviewed=True)):
            invalid.append(dict(other, rows=[dict(row, **change)]))
        for packet in invalid:
            with self.subTest(packet=packet), self.assertRaises(ValueError):
                evaluation.compare(data, plan, packet)
        plan["pairs"][0].reverse()
        with self.assertRaises(ValueError):
            evaluation.compare(data, plan, other)
