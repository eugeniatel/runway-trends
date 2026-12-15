"""Synthetic position-level checks. No image, model or external packet needed."""

from copy import deepcopy
from hashlib import sha256
from itertools import product
import json
import unittest

from runway_core.recognition.evaluation import analyze, threshold_diagnostics


def fixture(*groups):
    """Each group has prior and model codes. '-' omits a row, '_' omits a test."""
    rows = []
    packet = dict(version=1, features=["arc", "spot"],
                  definitions=dict(arc="A continuous arc", spot="A visible spot"), galleries=[])
    for i, (prior, model) in enumerate(groups):
        assert len(prior) == len(model)
        gallery = "set" + str(i)
        group = dict(id=gallery, rows=[])
        packet["galleries"].append(group)
        for n, (old, new) in enumerate(zip(prior, model), 1):
            source = f"synthetic-{gallery}-{n}"
            digest = sha256(source.encode()).hexdigest()
            group["rows"].append(dict(number=n, source=source, lower="unknown", sha256=digest,
                                      tests=dict(arc=old, spot="u"), regions={}, conflicts=[]))
            if new == "-":
                continue
            row = dict(gallery=gallery, number=n, sha256=digest, tests={}, scores={})
            if new != "_":
                row["tests"]["curve"] = new
                row["scores"]["curve"] = None
            rows.append(row)
    return rows, packet, {"curve": "arc"}


class ComparisonTests(unittest.TestCase):
    def test_equal_totals_hide_opposites_and_gallery_numbers_repeat(self):
        rows, reference, mapping = fixture(("10", "01"), ("11?", "11x"))
        report = analyze(rows[::-1], reference, mapping)
        result = report["pooled"]["curve"]
        self.assertEqual((result["n"], result["jointly_resolved"], result["opposites"]), (5, 4, 2))
        self.assertEqual(result["opposite_share_among_jointly_resolved"], .5)
        self.assertEqual(result["model_by_prior"]["1"]["0"], 1)
        self.assertEqual(result["model_by_prior"]["0"]["1"], 1)
        self.assertEqual(result["model"]["count_bounds"], [3, 4])
        self.assertEqual(result["prior"]["share_bounds"], [3/5, 4/5])
        self.assertEqual(result["model"]["positive_share_among_resolved"], 3/4)
        self.assertEqual(result["model"]["resolution_share"], 4/5)
        self.assertEqual(report["galleries"]["set0"]["curve"]["opposites"], 2)
        self.assertEqual(report["galleries"]["set1"]["curve"]["opposites"], 0)
        first = report["queue"][0]
        self.assertEqual((first["gallery"], first["issue"], first["positions"]),
                         ("set0", "opposite", [1, 2]))
        self.assertEqual(report["rows"][0]["sha256"], rows[0]["sha256"])
        self.assertEqual(report["rows"][0]["claims"]["curve"]["model"], "0")
        self.assertEqual(report["rows"][1]["claims"]["curve"]["model"], "1")

    def test_every_code_pair_and_omission_is_accounted_for_once(self):
        prior, model = zip(*product("10?xu", "10?xu-_"))
        report = analyze(*fixture((prior, model)))
        result = report["pooled"]["curve"]
        self.assertEqual((report["positions"], report["supplied_rows"]), (35, 30))
        for counts in result["model_by_prior"].values():
            self.assertEqual(counts, dict.fromkeys(["1", "0", "?", "x", "u"], 1) | {"disputed": 0})
        self.assertEqual(result["prior_positive_without_model_positive"], 6)
        self.assertEqual(result["model_positive_without_prior_positive"], 4)
        self.assertEqual(result["model"]["examined"], 20)
        self.assertEqual(result["prior"]["examined"], 28)
        self.assertEqual(result["model"]["unresolved"], 25)
        self.assertEqual(result["prior"]["unresolved"], 21)
        self.assertEqual([r["claims"]["curve"]["model"] for r in report["rows"][:7]],
                         ["1", "0", "?", "x", "u", "missing_row", "missing_test"])
        queue = report["queue"]
        self.assertEqual([q["priority"] for q in queue], sorted(q["priority"] for q in queue))
        for batch in queue:
            for position in batch["positions"]:
                claim = report["rows"][position - 1]["claims"]["curve"]
                self.assertEqual(batch["issue"], claim["issue"])
        queued = [p for q in queue for p in q["positions"]]
        self.assertCountEqual(queued, [i for i, (a, b) in enumerate(zip(prior, model), 1)
                                       if a != b or a not in ("1", "0")])

    def test_disputes_reopen_even_matching_raw_or_already_open_codes(self):
        rows, packet, mapping = fixture(("10?xu", "11111"))
        for r in packet["galleries"][0]["rows"]:
            r["conflicts"] = ["arc"]
        report = analyze(rows, packet, mapping)
        result = report["pooled"]["curve"]
        self.assertEqual(result["prior"]["counts"]["disputed"], 5)
        self.assertEqual(result["prior"]["raw_counts"], dict.fromkeys("10?xu", 1))
        self.assertEqual(result["prior"]["examined"], 4)
        self.assertEqual(result["prior"]["count_bounds"], [0, 5])
        self.assertEqual(result["jointly_resolved"], 0)
        self.assertEqual(result["opposites"], 0)
        self.assertIsNone(result["opposite_share_among_jointly_resolved"])
        self.assertIsNone(result["prior"]["positive_share_among_resolved"])
        self.assertEqual(report["queue"][0]["issue"], "disputed")
        self.assertEqual([r["claims"]["curve"]["prior_raw"] for r in report["rows"]], list("10?xu"))

    def test_priority_before_batch_size_and_overlap_stays_in_trace(self):
        rows, packet, mapping = fixture(("11", "0-"), ("11111", "00---"))
        packet["galleries"][0]["rows"][1]["conflicts"] = ["arc"]
        report = analyze(rows, packet, mapping)
        self.assertEqual([(b["issue"], b["gallery"], b["count"]) for b in report["queue"]],
                         [("opposite", "set1", 2), ("opposite", "set0", 1),
                          ("missing_row", "set1", 3), ("missing_row", "set0", 1)])
        claim = report["rows"][1]["claims"]["curve"]
        self.assertEqual((claim["model"], claim["prior"]), ("missing_row", "disputed"))

    def test_every_prediction_missing_stays_exposed(self):
        result = analyze(*fixture(("10x", "---")))
        self.assertEqual(result["missing_throughout"], ["curve"])
        self.assertEqual(result["pooled"]["curve"]["model"]["count_bounds"], [0, 3])
        self.assertEqual(result["queue"][0]["positions"], [1, 2, 3])
        self.assertEqual(result["exposure"]["independent_eligible"], 0)
        self.assertEqual(result["exposure"]["holdout"], [])
        self.assertFalse(result["exposure"]["independent_evaluation_run"])
        self.assertFalse(result["exposure"]["calibration_fitted"])
        self.assertTrue(result["operator_only"])
        keys = set()
        json.loads(json.dumps(result, allow_nan=False), object_hook=lambda d: keys.update(d) or d)
        self.assertFalse(keys & {"precision", "recall", "accuracy", "false_absence"})

    def test_multiple_proxies_share_one_question_without_merging(self):
        rows, packet, mapping = fixture(("1", "1"))
        mapping["bend"] = "arc"
        rows[0]["tests"].update(bend="0", spot="?")
        rows[0]["scores"].update(bend=.1, spot=.5)
        report = analyze(rows, packet, mapping)
        self.assertEqual(report["unmapped_model"], ["spot"])
        self.assertEqual(report["unmapped_prior"], ["spot"])
        self.assertEqual(report["prior_definitions"], {"arc": "A continuous arc"})
        self.assertEqual(report["pooled"]["bend"]["opposites"], 1)
        self.assertEqual(report["pooled"]["curve"]["opposites"], 0)
        self.assertEqual(report["queue"][0]["feature"], "bend")

    def test_deterministic_detached_json_with_optional_notes(self):
        rows, packet, mapping = fixture(("10x", "u?1"), ("1", "0"))
        rows[0].update(cues={"curve": "not inspected"}, regions={})
        mapping.update(second="spot")
        before = deepcopy((rows, packet, mapping))
        report = analyze(rows, packet, mapping)
        self.assertEqual(before, (rows, packet, mapping))
        replay = analyze(rows[::-1], packet, dict(reversed(list(mapping.items()))))
        self.assertEqual(json.dumps(report, allow_nan=False), json.dumps(replay, allow_nan=False))
        self.assertEqual(report, json.loads(json.dumps(report)))
        report["mapping"].clear()
        report["prior_definitions"].clear()
        report["rows"][0]["claims"]["curve"]["model"] = "1"
        self.assertEqual(before, (rows, packet, mapping))


class DiagnosticTests(unittest.TestCase):
    def test_inclusive_fixed_cuts_keep_zero_distinct_from_missing(self):
        summary = threshold_diagnostics([0, .25, .49999, None, .5, .75, 1])
        self.assertEqual((summary["n"], summary["scored"], summary["unscored"]), (7, 6, 1))
        self.assertEqual([v["count"] for v in summary["at_or_above"]], [6, 5, 3, 2, 1])
        self.assertEqual((summary["minimum"], summary["maximum"]), (0, 1))
        self.assertAlmostEqual(summary["mean"], 2.99999/6)
        for empty in ([], [None]):
            summary = threshold_diagnostics(empty)
            self.assertIsNone(summary["mean"])
            self.assertIsNone(summary["minimum"])
            self.assertIsNone(summary["maximum"])
            self.assertTrue(all(x["count"] == 0 for x in summary["at_or_above"]))

    def test_scores_do_not_change_states_or_depend_on_prior_codes(self):
        rows, packet, mapping = fixture(("1100", "10?x"))
        for row, score in zip(rows, [None, 1., .9, 0.]):
            row["scores"]["curve"] = score
        result = analyze(rows, packet, mapping)["pooled"]["curve"]
        self.assertEqual(result["scores"]["unscored"], 1)
        self.assertEqual(result["scores_by_model_code"]["0"]["maximum"], 1.)
        self.assertEqual(result["scores_by_model_code"]["?"]["minimum"], .9)
        self.assertEqual(result["model"]["count_bounds"], [1, 3])
        _, other, _ = fixture(("xxuu", "10?x"))
        changed = analyze(rows, other, mapping)["pooled"]["curve"]
        for field in ("model", "scores", "scores_by_model_code"):
            self.assertEqual(result[field], changed[field])


class InvalidInputs(unittest.TestCase):
    def test_bad_scores_and_missing_keys(self):
        rows, packet, mapping = fixture(("1", "1"))
        for score in [True, -1, 1.01, "1", [], {}, float("inf"), float("-inf"), float("nan")]:
            with self.subTest(score=score):
                with self.assertRaises(ValueError):
                    threshold_diagnostics([score])
                with self.assertRaises(ValueError):
                    analyze([dict(rows[0], scores=dict(curve=score))], packet, mapping)
        for bad in [dict(scores={}), dict(scores=None), dict(tests={"curve": 1}),
                    dict(tests=[]), dict(tests={"curve": "no"}), dict(tests={" ": "1"})]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze([dict(rows[0], **bad)], packet, mapping)

    def test_invalid_position_or_wrong_image_cannot_be_an_omission(self):
        rows, packet, mapping = fixture(("11", "11"))
        a, b = rows
        for bad in [None, [a, a], [{}], [dict(a, gallery="other")], [dict(a, number=True)],
                    [dict(a, number=0)], [dict(a, number=3)], [dict(a, sha256=b["sha256"])],
                    [dict(a, sha256="")], [dict(a, gallery=["set0"])]]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(bad, packet, mapping)

    def test_malformed_packet_and_mapping(self):
        rows, packet, mapping = fixture(("1", "1"))
        for bad in [None, {}, {"": "spot"}, {"curve": "other"}, {"curve": []}, {1: "arc"}]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(rows, packet, bad)
        for bad in [None, {}, dict(packet, version=True), dict(packet, version=2),
                    dict(packet, features=["arc", "arc"]), dict(packet, definitions={}),
                    dict(packet, galleries=[]), dict(packet, galleries=packet["galleries"] * 2)]:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(rows, bad, mapping)

    def test_inconsistent_reference(self):
        for bad in [dict(number=True), dict(number=3), dict(sha256="z"*64),
                    dict(tests={"arc": "0"}), dict(tests=dict(arc="1", spot="unknown")),
                    dict(conflicts=["arc", "arc"]), dict(conflicts=["other"]), dict(conflicts={})]:
            rows, packet, mapping = fixture(("10", "01"))
            packet["galleries"][0]["rows"][0].update(bad)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(rows, packet, mapping)
        rows, packet, mapping = fixture(("10", "01"))
        a, b = packet["galleries"][0]["rows"]
        b["sha256"] = a["sha256"]
        with self.assertRaises(ValueError):
            analyze([], packet, mapping)
