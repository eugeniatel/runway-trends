"""A synthetic, previously unseen draw through the operator workflow."""

import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from runway_core import dependencies as dep, evaluation, evidence, garments, measurement
from runway_core import observations as obs, runs, visual
from .test_phase5a_measurement import META, target
from .test_phase5a_review import workload
from .test_phase5f_scoring import ReviewCase


class Trial(ReviewCase):
    def plan(self, *features):
        tasks = []
        for f in features:
            bindings = self.targets(*(target(k, target_id=f + k, feature=f) for k in "ab"))
            roster = self.roster(bindings, name=f, feature_id=f)
            tasks.append(dict(roster=dep.population("E", roster), method="cue-test"))
            self.read("a", "absent", feature_id=f)
        exposure = {k: dict(exposure="unseen", captures={"c-" + k: "unseen"},
                            basis="Synthetic ledger") for k in "ab"}
        return dict(tasks=tasks, protocol=dict(selection="representative", blind=2, calibration=0),
                    exposure=exposure, seed="trial-1", **META)

    def test_joint_freeze_retry_and_permission_change(self):
        plan = self.plan("toe_exposure", "toe_division")
        locked = evaluation.freeze(self.c, "E", **plan)
        run = locked["run_id"]
        self.assertEqual(locked, evaluation.freeze(self.c, "E", **plan))
        self.assertEqual(locked, evaluation.recheck(self.c, run))
        self.assertEqual(len(locked["prediction_pins"]), 2)
        self.assertEqual(len(measurement.history(self.c, "E", kind="predictions")), 2)
        packet = evaluation.review_packet(self.c, run, "a", reviewer="reader")
        self.assertEqual([set(item) for item in packet], [{"token"}])
        for pin in locked["prediction_pins"]:
            self.assertEqual(packet, measurement.review_packet(self.c, "E", pin["revision"],
                                                               "a", reviewer="reader"))
        evidence.set_permission(self.c, "E", "studio", "evaluation", "denied",
                                expected_revision=1, reviewer="fixture", basis="synthetic change")
        with self.assertRaisesRegex(ValueError, "Stale"):
            evaluation.recheck(self.c, run)
        with self.assertRaisesRegex(ValueError, "Stale"):
            evaluation.freeze(self.c, "E", **plan)
        self.assertEqual(runs.status(self.c, run)["status"], "completed")

    def test_use_the_reserved_blind_group_without_redrawing(self):
        plan = self.plan("toe_exposure")
        plan["protocol"].update(blind=1, calibration=1)
        first = evaluation.freeze(self.c, "E", partition="calibration", **plan)
        p, = first["prediction_pins"]
        look, = self.detail(p["revision"])["payload"]["appearances"]
        self.judge(look)
        second = evaluation.freeze_blind(self.c, first["run_id"], **META)
        other, = second["prediction_pins"]
        self.assertEqual(first["allocation"], second["allocation"])
        self.assertNotEqual(first["run_id"], second["run_id"])
        self.assertEqual(self.detail(p["revision"])["parent"], self.detail(other["revision"])["parent"])
        self.assertEqual(set(self.detail(other["revision"])["payload"]["appearances"]), set("ab") - {look})
        self.assertEqual(evaluation.freeze_blind(self.c, first["run_id"], **META), second)
        with self.assertRaisesRegex(ValueError, "calibration"):
            evaluation.freeze_blind(self.c, second["run_id"], **META)

    def test_new_shared_source_after_draw_blocks_blind_release(self):
        plan = self.plan("toe_exposure")
        plan["protocol"].update(blind=1, calibration=1)
        trial = evaluation.freeze(self.c, "E", partition="calibration", **plan)
        self.intake(captures=[dict(capture_id="c-" + k, independence_group="same",
                                   independence_basis="New shared source") for k in "ab"])
        with self.assertRaisesRegex(ValueError, "sampling frame"):
            evaluation.recheck(self.c, trial["run_id"])
        with self.assertRaisesRegex(ValueError, "sampling frame"):
            evaluation.review_packet(self.c, trial["run_id"], "a", reviewer="reader")
        self.assertEqual(self.c.execute("SELECT count(*) FROM obs_blind_views").fetchone()[0], 0)
        with self.assertRaisesRegex(ValueError, "sampling frame"):
            evaluation.freeze_blind(self.c, trial["run_id"], **META)
        self.assertEqual(len(measurement.history(self.c, "E", kind="predictions")), 1)

    def test_work_file_freeze_then_read_only_recheck(self):
        plan = dict(self.plan("toe_exposure"), event_id="E")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "work.sqlite"
            dest = sqlite3.connect(path)
            try:
                self.c.backup(dest)
            finally:
                dest.close()
            args = [sys.executable, "-B", "-E", "-S", "-m", "runway_core.evaluation", "--db", str(path)]
            locked = subprocess.run(args + ["freeze", "-"], input=json.dumps(plan),
                                    capture_output=True, text=True, timeout=30)
            self.assertEqual(locked.returncode, 0, locked.stderr)
            prior = path.read_bytes()
            check = subprocess.run(args + ["recheck", json.loads(locked.stdout)["run_id"]],
                                   capture_output=True, text=True, timeout=30)
            self.assertEqual(check.returncode, 0, check.stderr)
            self.assertEqual(check.stdout, locked.stdout)
            self.assertEqual(path.read_bytes(), prior)

    def test_failure_cannot_leave_a_partial_split(self):
        plan = self.plan("toe_exposure", "toe_division")
        plan["tasks"][-1]["method"] = "unrelated-method"
        with self.assertRaises(ValueError):
            evaluation.freeze(self.c, "E", **plan)
        for kind in ("split", "predictions"):
            self.assertEqual(measurement.history(self.c, "E", kind=kind), [])
        plan["tasks"][-1]["method"] = "cue-test"
        self.assertEqual(len(evaluation.freeze(self.c, "E", **plan)["prediction_pins"]), 2)

    def test_replay_audit_and_reopen_reference(self):
        f = "toe_exposure"
        trial = evaluation.freeze(self.c, "E", **self.plan(f))
        key = trial["run_id"]
        pin, = trial["prediction_pins"]
        self.judge("a")
        self.judge("b")
        rev = measurement.save_audit(self.c, "E", "audit", predictions_revision=pin["revision"],
                                     workload=workload(f + "a", f + "b"), **META)
        audits = [dep.measurement("E", rev, kind="audit")]
        packet = evaluation.report(self.c, key, audits)
        self.assertEqual(packet["status"], "rehearsal")
        self.assertEqual(packet["reliability"]["event_id"], "E")
        self.assertIsNone(packet["reference"])
        self.assertEqual(self.detail(rev)["payload"]["scores"]["missed_positives"], 2)
        for invalid in ([], [pin], audits * 2):
            with self.assertRaises(ValueError):
                evaluation.report(self.c, key, invalid)
        self.read("b", "absent", stage="blind", author="new-review")
        with self.assertRaisesRegex(ValueError, "Stale"):
            evaluation.report(self.c, key, audits)
        self.assertEqual(evaluation.recheck(self.c, key), trial)

    def test_declared_inventory_exposes_miss_outside_frozen_proposals(self):
        f = "garments_independence"
        self.rules[f] = obs.define_rule(self.c, f, garments.FEATURES[f], **META)
        self.entity("a", "coat")
        self.intake(targets=[target("a", "unspecified", target_id="coat", feature=f,
                                    region="whole", unit="coat candidate")])
        roster = self.roster([dict(target_id="coat", entity_id="coat")], feature_id=f, level="detection")
        observation = dict(side="unspecified", region="whole", feature_id=f, value="Independent garment")
        self.read(entity_id="coat", **observation)
        ledger = {k: dict(exposure="unseen", captures={"c-" + k: "unseen"},
                          basis="Synthetic declaration") for k in "ab"}
        trial = evaluation.freeze(self.c, "E", tasks=[dict(roster=dep.population("E", roster),
            method="cue-test")], protocol=dict(selection="targeted", targets=["a"], blind=1, calibration=0),
            exposure=ledger, seed="trial-1", **META)
        pin, = trial["prediction_pins"]
        opaque, = evaluation.review_packet(self.c, trial["run_id"], "a", reviewer="reader")
        sweep = dict(tokens=[opaque["token"]], status="complete", reason="Synthetic inspection")
        regions = {k: dict(sweep) for k in visual.ZONES}
        reviews = []
        self.entity("a", "belt")
        for item in ("coat", "belt"):
            first = self.read(stage="blind", author="reader", entity_id=item, **observation)
            reviews.append(dep.observation("E", first))
            decision = self.read(stage="adjudication", entity_id=item, inputs=[first], **observation)
            if item == "coat":
                match = dep.observation("E", decision)
        regions["torso_back"]["readings"] = reviews
        exposure = dict(appearance="unseen", captures={"c-a": "unseen"}, features={f: "unseen"},
                        drafts="unseen", scores="unseen", publisher_hints="unseen",
                        other_reviews="unseen", basis="Synthetic declaration")
        inventory = [dict(appearance_id="a", reviewer="reader", exposure=exposure,
                          whole=sweep, regions=regions)]
        links = dict(matcher="matcher", method="synthetic", basis="Simulated review",
                     matches=[dict(prediction=pin, unit_id="coat", reference=match, reason="Same coat")])
        rev = measurement.save_audit(self.c, "E", "audit", predictions_revision=pin["revision"],
                                     workload=workload("coat"), **META)
        args = (self.c, trial["run_id"], [dep.measurement("E", rev, kind="audit")])
        result = evaluation.report(*args, inventory=inventory, links=links)
        self.assertNotIn(opaque["token"], json.dumps(result))
        audit, = result["reliability"]["audits"]
        self.assertEqual(audit["scores"]["eligible"], 1)
        self.assertIn("targeted", audit["uncertainty"]["reasons"])
        task, = result["reference"]["tasks"]
        self.assertEqual(task["complete_scope"]["recall"], 0.5)
        self.assertEqual(len(task["off_roster"]), 1)
        del regions["nails"]
        partial = evaluation.report(*args, inventory=inventory, links=links)
        self.assertIsNone(partial["reference"]["tasks"][0]["complete_scope"]["recall"])
