"""Rehearse D44/D63–68 from local evidence through a two-event operator draft."""

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from runway_core import compare, db, evidence, observations
from runway_core.compare.contract import contrast
from runway_core.synthesis.replay import digest
from .phase8_fixture import FEATURE, META, PairFixture


def spec(dataset):
    return dict(event_id=dataset["event_id"],
                measurements={k: v["pin"] for k, v in dataset["questions"].items()})


def result(packet, kind, question="skirt"):
    row, = [r for r in packet["results"] if r["kind"] == kind and question in r["question_ids"]]
    return row


class Comparison(PairFixture):
    def plan(self, left="11??", right="1110"):
        return dict(left=spec(self.event("A", {"skirt": left})),
                    right=spec(self.event("B", {"skirt": right})),
                    matches={"skirt": dict(left="skirt", right="skirt")})

    def test_repeated_look_and_source_ids_stay_local_across_all_five_packages(self):
        a = spec(self.event("A", {"skirt": "11100", "coat": "10100"}))
        b = spec(self.event("B", {"skirt": "10101", "coat": "01011"}))
        b["measurements"]["bottom"] = b["measurements"].pop("skirt")
        matches = dict(skirt=dict(left="skirt", right="bottom"), coat=dict(left="coat", right="coat"))
        plan = dict(left=a, right=b, matches=matches, analyses=[
            dict(module="measures", request=dict(question="skirt")),
            dict(module="patterns", request=dict(kind="cooccurrence", questions=["skirt", "coat"],
                                                 unit="appearance")),
            dict(module="sensitivity", request=dict(question="skirt", orders={
                s: [dict(name="walk", kind="reconciled")] for s in ("left", "right")}))])
        for side in ("left", "right"):
            plan[side]["orders"] = True
        original = deepcopy(plan)
        changes = self.c.total_changes
        packet = compare.analyze(self.c, plan)
        self.assertEqual(plan, original)
        self.assertEqual(packet["status"], "draft")
        self.assertEqual(len(packet["results"]), 3)
        self.assertTrue(packet["findings"])
        skirt = result(packet, "prevalence")
        self.assertEqual(skirt["summary"]["contrast"]["direction"], "equal")
        self.assertEqual(skirt["support"], {"left": ["a", "b", "c"], "right": ["a", "c", "e"]})
        joint = result(packet, "cooccurrence")
        self.assertEqual(joint["summary"]["contrast"]["difference_pp"], -20)
        self.assertEqual(joint["support"], {"left": ["a", "c"], "right": ["e"]})
        for side, event in (("left", "A"), ("right", "B")):
            source, = packet["sources"][side]
            self.assertEqual(source["source_id"], "studio")
            self.assertEqual(source["locator"], "urn:synthetic:" + event)
            self.assertEqual(source["permissions"]["publication"]["decision"], "unknown")
            for pin in plan[side]["measurements"].values():
                self.assertIn(pin, joint["pins"])
        order, = result(packet, "sensitivity")["summary"]["orders"]["comparisons"]
        self.assertEqual(order["run_count_difference"], 2)
        self.assertIs(order["same_occurrence_positions"], False)
        self.assertEqual(packet, compare.recheck(self.c, json.loads(json.dumps(packet))))
        self.assertEqual(self.c.total_changes, changes)
        self.assertFalse(self.c.in_transaction)

    def test_classification_can_reverse_an_apparent_difference(self):
        draft = compare.analyze(self.c, self.plan())
        row = result(draft, "prevalence")
        self.assertEqual(row["unresolved"], dict(left=["c", "d"], right=[]))
        self.assertEqual(row["summary"]["contrast"],
                         dict(bounds_pp=[-25, 25], difference_pp=None, direction="unresolved"))
        self.assertEqual(result(draft, "sensitivity")["summary"]["envelope"], row["summary"]["contrast"])

    def test_unsupported_match_is_visible_beside_a_comparable_question(self):
        a = spec(self.event("A", {"skirt": "10", "coat": "11"}))
        b = spec(self.event("B", {"skirt": "11", "cape": "00"}))
        plan = dict(left=a, right=b, matches={"skirt": dict(left="skirt", right="skirt"),
                                              "outer": dict(left="coat", right="cape")})
        draft = compare.analyze(self.c, plan)
        self.assertEqual(draft["pair"]["matches"]["outer"]["status"], "blocked")
        self.assertTrue(draft["pair"]["matches"]["outer"]["reasons"])
        self.assertEqual(result(draft, "prevalence")["summary"]["contrast"]["difference_pp"], 50)
        self.assertTrue(all("outer" not in r["question_ids"] for r in draft["results"]))
        del plan["matches"]["skirt"]
        self.assertEqual(compare.analyze(self.c, plan)["results"], [])

    def test_compatible_local_rule_numbers_reach_every_producer(self):
        # Detached module inputs can come from different databases. The CLI
        # separately requires both events to be in one current work file.
        from runway_core.compare import alignment, findings, measures, patterns, sensitivity
        from runway_core.observations.definitions import DEFINITIONS

        left = self.event("A", {"skirt": "01", "coat": "11"})
        other = sqlite3.connect(":memory:")
        self.addCleanup(other.close)
        db.migrate(other)
        with patch.object(self, "c", other):
            self.rule_revision = observations.define_rule(other, FEATURE, DEFINITIONS[FEATURE], **META)
            right = self.event("B", {"skirt": "11", "coat": "00"})
        self.assertNotEqual(left["rules"][FEATURE]["rule_revision"], self.rule_revision)
        pair = alignment.align(left, right, {n: dict(left=n, right=n) for n in ("skirt", "coat")})
        req = dict(question="skirt")
        joint = dict(kind="cooccurrence", questions=["skirt", "coat"], unit="appearance")
        rows = [producer.analyze(pair, request)["results"][0] for producer, request in (
            (measures, req), (sensitivity, req), (patterns, joint))]
        draft = findings.summarize(pair, rows, {})
        self.assertEqual({r["measure"]: r["contrast"]["difference_pp"] for r in draft["findings"]},
                         dict(prevalence=50, joint=-50))

    def test_recalculation_rejects_an_edited_draft_even_with_updated_digest(self):
        draft = compare.analyze(self.c, self.plan("10000", "1110"))
        row = result(draft, "prevalence")
        self.assertEqual(row["summary"]["contrast"]["difference_pp"], 55)
        row["support"]["left"] = ["d"]
        draft.pop("fingerprint")
        draft["fingerprint"] = digest(draft)
        with self.assertRaises(ValueError):
            compare.recheck(self.c, draft)

    def test_permissions_and_revised_readings_are_rechecked_on_both_sides(self):
        plan = self.plan()
        draft = compare.analyze(self.c, plan)
        evidence.set_permission(self.c, "B", "studio", "publication", "denied",
            reviewer="fixture", basis="Synthetic restriction", expected_revision=0)
        with self.assertRaises(ValueError):
            compare.recheck(self.c, draft)
        current = compare.analyze(self.c, plan)
        self.assertEqual(current["results"], draft["results"])
        self.revise("A", "skirt", "a", "0")
        with self.assertRaises(ValueError):
            compare.recheck(self.c, current)
        with self.assertRaises(ValueError):
            compare.analyze(self.c, plan)

    def test_no_implicit_matches_foreign_pins_untrusted_results_or_stale_reads(self):
        plan = self.plan("10", "01")
        cases = [dict(plan, matches={}), dict(plan, right=plan["left"]), dict(plan, results=[]),
                 dict(plan, left=dict(plan["left"], orders=1)), dict(plan, analyses=[]),
                 dict(plan, analyses=[dict(module="synthesis", request={})]),
                 dict(plan, left=dict(plan["left"], measurements=plan["right"]["measurements"]))]
        for i, invalid in enumerate(cases):
            with self.subTest(case=i), self.assertRaises(ValueError):
                compare.analyze(self.c, invalid)
            self.assertFalse(self.c.in_transaction)
        draft = compare.analyze(self.c, plan)
        self.c.execute("BEGIN")
        with self.assertRaises(ValueError):
            compare.recheck(self.c, draft)
        self.assertTrue(self.c.in_transaction)
        self.c.rollback()

    def test_cli_matches_api_round_trips_and_leaves_the_work_file_untouched(self):
        plan = self.plan("10", "11")
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "comparison.sqlite"
            target = sqlite3.connect(path)
            try:
                self.c.backup(target)
            finally:
                target.close()
            before = path.read_bytes()
            expected = compare.analyze(self.c, plan)
            cmd = [sys.executable, "-B", "-E", "-S", "-m", "runway_core.compare", "--db", str(path)]
            for action, value in (("analyze", plan), ("recheck", expected)):
                run = subprocess.run(cmd + [action, "-"], input=json.dumps(value), text=True,
                                     capture_output=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr)
                self.assertEqual(json.loads(run.stdout), expected)
            bad = subprocess.run(cmd + ["analyze", "-"], input='{"left":1,"left":2}', text=True,
                                 capture_output=True, timeout=30)
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("Duplicate JSON", bad.stderr)
            self.assertEqual(before, path.read_bytes())


class ClassificationLimits(unittest.TestCase):
    def test_classify_before_rounding_and_reject_inconsistent_ledgers(self):
        n = 2 ** 54
        left = dict(eligible=n, present=n - 1, unresolved=0)
        right = dict(eligible=n, present=n, unresolved=0)
        self.assertEqual(float((n - 1) / n), 1.0)
        self.assertEqual(contrast(left, right)["direction"], "higher")
        self.assertEqual(contrast(right, left)["difference_pp"], -100 / n)
        for bad in (dict(left, present=True), dict(left, unresolved=2), dict(left, absent=0)):
            with self.assertRaises(ValueError):
                contrast(bad, right)
