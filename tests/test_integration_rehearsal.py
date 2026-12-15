"""Run the entire fictional walk once, including replays on fresh connections."""

import json
import subprocess
import sys
import unittest


COMMAND = [sys.executable, "-B", "-E", "-S", "-m", "tests.rehearsal"]


class Rehearsal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        completed = subprocess.run(COMMAND, capture_output=True, text=True, timeout=180)
        if completed.returncode:
            raise AssertionError(completed.stderr)
        cls.result = json.loads(completed.stdout)
        cls.before = cls.result["before"]
        cls.after = cls.result["after"]

    def test_no_option_for_supplying_an_existing_database(self):
        completed = subprocess.run(COMMAND + ["--db", "unused.sqlite"],
                                   capture_output=True, text=True, timeout=15)
        self.assertEqual(completed.returncode, 2)
        self.assertIn("unrecognized arguments", completed.stderr)

    def test_detail_supplies_evidence_without_an_extra_look(self):
        old, new = self.before["collection"], self.after["collection"]
        self.assertEqual(old["unit"], "appearance")
        self.assertEqual([c["open"]["eligible"] for c in (old, new)], [5, 5])
        self.assertEqual([c["open"]["present"] for c in (old, new)], [3, 2])
        correction = self.result["correction"]
        self.assertEqual(correction["target"], "open-b-left")
        self.assertCountEqual(correction["views"], ["v-b", "detail-b"])
        self.assertLess(*correction["readings"])
        self.assertEqual(correction["retained_measurements"], 11)
        self.assertEqual(correction["changed_questions"], ["open"])
        self.assertCountEqual(correction["stale_drafts_blocked"],
                              ["collection", "pair", "history", "overview"])

    def test_ambiguous_division_does_not_make_the_overlap_ambiguous(self):
        for group in ("collection", "pair", "history"):
            self.assertEqual(self.before[group]["split"], self.after[group]["split"])
        old, new = self.before["collection"], self.after["collection"]
        split = new["split"]
        self.assertEqual((split["unresolved"], split["minimum"], split["maximum"]), (1, .4, .6))
        self.assertEqual(self.after["pair"]["split"]["bounds_pp"], [-20, 0])
        self.assertEqual([c["overlap"]["present"] for c in (old, new)], [2, 1])
        self.assertTrue(all(c["overlap"]["unresolved"] == 0 for c in (old, new)))

    def test_positions_not_just_totals(self):
        old, new = (d["collection"]["open_sequence"] for d in (self.before, self.after))
        self.assertEqual(old["positions"], list("abcde"))
        self.assertEqual(new["positions"], old["positions"])
        self.assertEqual((old["run_lengths"], new["run_lengths"]), ([3], [1, 1]))
        self.assertEqual((old["returns"], new["returns"]), ([], [["a", "c"]]))

    def test_change_disappears_for_both_comparisons(self):
        for result, rate in ((self.before, 20), (self.after, 0)):
            pair, path = result["pair"], result["history"]["open"]
            self.assertEqual((pair["left"], pair["right"]), ("B-2025", "A-2025"))
            self.assertEqual(pair["open"]["difference_pp"], rate)
            self.assertEqual(path["houses"]["A"]["latest_change_pp"], [rate, rate])
            self.assertEqual(path["houses"]["B"]["counts"], ["0/5", "2/5", "2/5"])
            self.assertEqual(path["panel"]["houses_present"], "2/2")
            self.assertEqual(path["panel"]["pooled_looks_change_pp"], [rate / 2] * 2)
            self.assertEqual(path["panel"]["equal_house_change_pp"], [rate / 2] * 2)
            self.assertEqual(path["panel"]["status"], "inconclusive")

    def test_work_counts_exclude_the_archive_and_separate_revisions(self):
        workload = self.result["workload"]
        first, extra = workload["new_show"], workload["correction"]
        self.assertEqual((first["appearances"], first["views"]), (5, 6))
        self.assertEqual((first["permission_decisions"], first["match_reviews"],
                          first["order_reviews"], first["visibility_reviews"]), (2, 6, 4, 22))
        self.assertEqual(first["visual_runs"], 5)
        for field in ("targets", "machine_drafts", "assisted_readings", "adjudications"):
            self.assertEqual(first[field], 20)
        self.assertEqual(extra, dict(assisted_readings=1, assisted_revisions=1, adjudications=1,
                                     adjudication_revisions=1, measurements=1, measurement_revisions=1))
