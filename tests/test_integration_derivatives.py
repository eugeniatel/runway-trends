"""Synthetic D42 locks must retain all permission revisions behind each crop."""

from runway_core import dependencies, evaluation, evidence, measurement, observations
from .test_phase5a_measurement import META, target
from .test_phase5a_review import workload
from .test_phase5f_scoring import ReviewCase


class DerivativeRights(ReviewCase):
    def permission(self, source, action, decision="allowed", previous=0):
        evidence.set_permission(self.c, "E", source, action, decision, expected_revision=previous,
                                reviewer="fixture", basis="Synthetic permission")

    def setUp(self):
        super().setUp()
        # Only the final crop is matched. Its ancestors have independent sources.
        self.intake(sources=[dict(source_id=k, medium="photo", locator="urn:" + k)
                             for k in ("original", "editor")],
                    slots=[dict(slot_id=k, source_id=source, kind=kind, parent_id=parent,
                                capture_id="c-a", locator="urn:slot:" + k,
                                views=[dict(view_id=k, subject_id="test", usable=True)])
                           for k, source, kind, parent in (
                               ("photo", "original", "photo", None),
                               ("resize", "editor", "resize", "photo"),
                               ("crop", "studio", "crop", "resize"))])
        evidence.review(self.c, "E", "crop", "matched", "a", reviewer="fixture",
                        basis="Synthetic crop", expected_revision=0)
        self.permission("original", "derivatives")
        self.permission("editor", "derivatives")
        self.permission("editor", "evaluation")
        roster = self.roster(self.targets(target("a"), target("b")))
        self.read("a", "absent")
        self.plan = dict(tasks=[dict(roster=dependencies.population("E", roster), method="cue-test")],
                         protocol=dict(selection="representative", blind=2, calibration=0),
                         exposure={k: dict(exposure="unseen", captures={"c-" + k: "unseen"},
                                           basis="Synthetic ledger") for k in "ab"},
                         seed="synthetic", **META)

    def test_missing_original_evaluation_rolls_back(self):
        with self.assertRaisesRegex(PermissionError, "evaluation on original"):
            evaluation.freeze(self.c, "E", **self.plan)
        for kind in ("split", "predictions"):
            self.assertEqual(measurement.history(self.c, "E", kind=kind), [])

    def test_excluded_crops_do_not_expand_the_permission_scope(self):
        self.plan["protocol"] = dict(selection="targeted", targets=["b"], blind=1, calibration=0)
        lock = evaluation.freeze(self.c, "E", **self.plan)
        self.assertEqual([view["view_id"] for view in lock["permissions"]], ["v-b"])

    def test_revoked_then_regranted_rights_do_not_restore_the_lock(self):
        self.permission("original", "evaluation")
        lock = evaluation.freeze(self.c, "E", **self.plan)
        key = lock["run_id"]
        pin, = lock["prediction_pins"]
        crop, = [v for v in lock["permissions"] if v["view_id"] == "crop"]
        self.assertEqual(crop["ancestors"], [
            dict(view_id="photo", source_id="original", derivatives=1, evaluation=1),
            dict(view_id="resize", source_id="editor", derivatives=1, evaluation=1)])
        self.judge("a")
        self.judge("b")
        revision = measurement.save_audit(self.c, "E", "audit", predictions_revision=pin["revision"],
                                          workload=workload("a-left", "b-left"), **META)
        audits = [dependencies.measurement("E", revision, kind="audit")]
        self.assertEqual(evaluation.report(self.c, key, audits)["run_id"], key)

        def assert_blocked(error):
            with self.assertRaises(error):
                evaluation.recheck(self.c, key)
            with self.assertRaises(error):
                evaluation.freeze(self.c, "E", **self.plan)
            with self.assertRaises(error):
                evaluation.report(self.c, key, audits)

        self.permission("editor", "derivatives", "denied", previous=1)
        with self.assertRaises(PermissionError):
            observations.packet_key(self.c, "E", "a", reviewer="blind")
        assert_blocked(PermissionError)
        self.permission("editor", "derivatives", previous=2)
        self.assertTrue(observations.packet_key(self.c, "E", "a", reviewer="blind"))
        assert_blocked(ValueError)
        self.assertEqual(len(measurement.history(self.c, "E", kind="predictions")), 1)
