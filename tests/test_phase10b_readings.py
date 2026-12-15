"""The scripted review must exercise real draft, evidence and revision paths."""

from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from runway_core import db, evidence, observations as obs, visual
from .rehearsal import intake, readings


MARKS = {"open": "11100", "split": "1100?"}


class SyntheticReadings(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        db.migrate(self.c)
        self.rules = visual.install_rules(self.c)["revisions"]
        self.event = intake.register(self.c, Path(temp.name), "A", 2025)

    def test_five_runs_and_twenty_pinned_review_chains(self):
        readings.inspect(self.c, self.event, MARKS, self.rules)
        drafts = obs.current(self.c, self.event)
        runs = {d["run_id"] for d in drafts}
        self.assertEqual(len(runs), 5)
        for run_id in runs:
            state = visual.status(self.c, run_id)
            self.assertEqual(list(state["completed"]), list(visual.PASSES))
            self.assertEqual(list(state["current_drafts"].values()), [True] * 4)
        expected = {"1": "present", "0": "absent", "?": "indeterminate"}
        finals = obs.current(self.c, self.event, stage="adjudication")
        self.assertEqual(len(finals), 20)
        for row in finals:
            name = {"toe_exposure": "open", "toe_division": "split"}[row["feature_id"]]
            look, side = row["appearance_id"], row["side"]
            mark = MARKS[name]["abcde".index(look)] if side == "left" else "0"
            chain = obs.trace(self.c, self.event, row["revision_id"])
            self.assertEqual([item["stage"] for item in chain], ["draft", "assisted", "adjudication"])
            self.assertEqual([item["origin"] for item in chain], ["machine", "human", "human"])
            for item in chain:
                self.assertEqual(item["status"], expected[mark])
                self.assertEqual(item["rule_revision"], self.rules[row["feature_id"]])
                self.assertEqual(bool(item["negative_coverage"]), mark == "0")
                views = {"v-b", "detail-b"} if (look, side) == ("b", "left") else {"v-" + look}
                self.assertEqual({(e["view_id"], e["side"], e["match_revision"])
                                  for e in item["evidence"]}, {(v, side, 1) for v in views})
                if mark == "?":
                    self.assertTrue(item["missing"] and item["alternatives"])
                    self.assertEqual(item["evidence"][0]["visibility"], "partial")
                    self.assertIn("notch", item["evidence"][0]["clue"])

    def test_only_the_two_left_opening_reviews_are_superseded(self):
        readings.inspect(self.c, self.event, MARKS, self.rules)
        before = obs.history(self.c, self.event)
        readings.correct(self.c, self.event, self.rules)
        with self.assertRaises(ValueError):
            readings.correct(self.c, self.event, self.rules)
        after = obs.history(self.c, self.event)
        self.assertEqual((len(before), len(after)), (60, 62))
        self.assertEqual(obs.stale(self.c, self.event), [])
        revised = [r for r in after if r["previous"]]
        self.assertEqual([r["stage"] for r in revised], ["assisted", "adjudication"])
        changed = {r["previous"] for r in revised}
        self.assertEqual([r for r in before if r["revision_id"] not in changed],
                         [r for r in after if r["current"] and not r["previous"]])
        for row in revised:
            old = obs.detail(self.c, self.event, row["previous"])
            new = obs.detail(self.c, self.event, row["revision_id"])
            self.assertEqual((old["entity_id"], old["feature_id"], old["side"]),
                             ("shoe-b", "toe_exposure", "left"))
            self.assertEqual((old["status"], new["status"]), ("present", "absent"))
            self.assertEqual(old["superseded_by"], new["revision_id"])
            self.assertIn("transparent", new["reason"])
            self.assertTrue(new["negative_coverage"])
            self.assertEqual({e["view_id"] for e in old["evidence"]}, {"v-b", "detail-b"})
            self.assertEqual({e["view_id"]: e["role"] for e in new["evidence"]},
                             {"v-b": "context", "detail-b": "support"})
        draft, review, judge = obs.trace(self.c, self.event, revised[-1]["revision_id"])
        self.assertEqual(draft["status"], "present")
        self.assertEqual(obs.detail(self.c, self.event, review["previous"])["inputs"],
                         [draft["revision_id"]])
        self.assertEqual(review["inputs"], [draft["revision_id"]])
        self.assertEqual(judge["inputs"], [review["revision_id"]])

    def test_failed_adjudication_rolls_back_assisted_correction(self):
        readings.inspect(self.c, self.event, MARKS, self.rules)
        before = obs.history(self.c, self.event)
        record = obs.record

        def interrupt(*args, **kwargs):
            if kwargs["stage"] == "adjudication":
                raise RuntimeError("interrupted")
            return record(*args, **kwargs)

        with patch.object(obs, "record", interrupt), self.assertRaisesRegex(RuntimeError, "interrupted"):
            readings.correct(self.c, self.event, self.rules)
        self.assertEqual(obs.history(self.c, self.event), before)
        self.assertFalse(self.c.in_transaction)

    def test_invalid_marks_and_stale_detail_cannot_create_reviews(self):
        for marks in (dict(MARKS, open="1110"), dict(MARKS, split="1100x"), {"split": "1100?"}):
            with self.assertRaises(ValueError):
                readings.inspect(self.c, self.event, marks, self.rules)
        self.assertEqual(obs.history(self.c, self.event), [])
        readings.inspect(self.c, self.event, MARKS, self.rules)
        with self.assertRaisesRegex(ValueError, "Only A-2025"):
            readings.correct(self.c, "B-2025", self.rules)
        with self.assertRaisesRegex(ValueError, "initial simulated"):
            readings.correct(self.c, self.event, dict(self.rules, toe_exposure=0))
        evidence.review(self.c, self.event, "detail-b", "disputed", "b", reviewer="simulated",
                        basis="Synthetic match challenged", expected_revision=1)
        before = obs.history(self.c, self.event)
        with self.assertRaisesRegex(ValueError, "current left toe"):
            readings.correct(self.c, self.event, self.rules)
        self.assertEqual(obs.history(self.c, self.event), before)
