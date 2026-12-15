"""Exercise Phase 5 across package and process boundaries with synthetic data."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from runway_core import db, dependencies as dep, evidence, measurement, observations
from .test_phase5a_measurement import META
from .test_phase5f_scoring import ReviewCase


class IntegratedReview(ReviewCase):
    def cli(self, module, *args, data=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "synthetic.sqlite"
            with closing(sqlite3.connect(path)) as copy:
                self.c.backup(copy)
            result = subprocess.run(
                [sys.executable, "-B", "-E", "-S", "-m", "runway_core." + module,
                 "--db", str(path), *args], cwd=db.ROOT, capture_output=True,
                input=json.dumps(data), text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads(result.stdout)

    def test_joint_freeze_matches_api_and_preserves_value_disagreement(self):
        shoulder = "garments_shoulder_coverage"
        tasks = [self.task(shoulder, region="shoulder"), self.task("toe_exposure")]
        for look in ("a", "b"):
            self.read(look, region="shoulder", feature_id=shoulder, value="none")
            self.read(look)
        fields = dict(META, event_id="E", split_revisions=tasks, partition="blind")
        exported = self.cli("measurement", "freeze-joint-predictions", "-", data=fields)
        locks = measurement.freeze_joint_predictions(self.c, **fields)
        self.assertEqual(exported, locks)
        for look in ("a", "b"):
            self.judge(look, region="shoulder", feature_id=shoulder, value="full")
            self.judge(look)
        self.assertEqual(self.audit(locks[0])["error_counts"], {"different_value": 2})
        self.assertEqual(self.audit(locks[1])["scores"]["accuracy"], 1)

    def order(self, key, before, after, status="supported"):
        revision = evidence.record_order(
            self.c, "E", key, before_view="v-" + before, after_view="v-" + after,
            source_id="studio", locator="urn:synthetic", kind="reconciled",
            basis="Synthetic walk", reviewer="reviewer", status=status)
        return dep.order("E", key, revision)

    def finding(self, key, *inputs, challenges=()):
        return dep.derive(self.c, "E", "finding", key, inputs=inputs, challenges=challenges,
                          scope="synthetic", method="fixture", **META,
                          payload=dict(statement=key, limitations="Synthetic only", uncertainty="Open"))

    def test_new_reconciled_path_reopens_sequence_only(self):
        self.register(["c", "d"])
        count = measurement.measure(self.c, "E", "toes", **META,
                                    roster_revision=self.roster(unit="appearance"))
        frequency = self.finding("frequency", dep.measurement("E", count))
        pair = self.order("first", "a", "b")
        sequence = self.finding("sequence", frequency, pair)
        self.finding("discussion", sequence)
        self.finding("unrelated", self.order("other", "c", "d"))
        self.order("second", "b", "c")
        self.assertEqual(len(observations.current_results(self.c, "E")), 4)
        self.order("third", "c", "a")
        self.assertEqual(evidence.coverage(self.c, "E")["sequence"]["disputed_pairs"], 3)
        current = self.cli("observations", "current-results", "E", "--kind", "finding")
        self.assertEqual(current, observations.current_results(self.c, "E", kind="finding"))
        self.assertEqual([item["object_id"] for item in current], ["frequency", "unrelated"])
        self.assertEqual(observations.detail(self.c, "E", sequence["revision"])["invalid"][0]["cause"],
                         "order.contested")
        with self.assertRaisesRegex(ValueError, "contested"):
            self.finding("unsupported", pair)
        self.finding("alternative", frequency, challenges=[pair])

    def test_new_dispute_does_not_rewrite_the_original_evidence(self):
        pair = self.order("walk", "a", "b")
        result = self.finding("order", pair)
        self.order("challenge", "a", "b", status="disputed")
        self.assertFalse(observations.detail(self.c, "E", result["revision"])["current"])
        original = observations.trace(self.c, "E", result["revision"])[0]
        self.assertEqual(original["payload"]["order"]["status"], "supported")
        self.assertIn("contested", original["invalid"])
