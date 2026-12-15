"""Operator rehearsal on synthetic Phase 5 ledgers with simulated review inputs."""

from copy import deepcopy
import json

from runway_core import dependencies as dep, evidence, measurement as m
from runway_core.evaluation import reliability
from runway_core.measurement import storage
from runway_core.observations.storage import dump
from runway_core.synthesis.replay import digest
from tests.test_phase5a_measurement import META
from tests.test_phase5a_review import assignment, workload
from tests.test_phase5f_scoring import ReviewCase


class Reliability(ReviewCase):
    def save(self, lock, name="audit", *, work=None, previous=None):
        if work is None:
            work = workload(*self.detail(lock)["payload"]["decisions"])
        revision = m.save_audit(self.c, "E", name, predictions_revision=lock, workload=work,
                                previous=previous, **META)
        return dep.measurement("E", revision, kind="audit")

    def summarize(self, *pins, **design):
        return reliability.summarize(self.c, "E", list(pins), design)

    def test_replay_frozen_drafts_current_references_and_condition_breakdown(self):
        split = self.task("toe_exposure")
        first = self.read(status="absent")
        self.read("b")
        lock = self.freeze(split)
        self.read(previous=first)  # A revised draft cannot erase the frozen false absence.
        readers = [self.read(stage="blind", author=k, status=s)
                   for k, s in (("one", "present"), ("two", "absent"))]
        decision = self.read(stage="adjudication", inputs=readers)
        self.judge("b", "absent")
        work = workload("toe_exposure-a", "toe_exposure-b")
        work["toe_exposure-a"].update(condition="diffuse", owner_minutes=1, route="method",
                                      rationale="Rehearse disagreement")
        pin = self.save(lock, work=work)
        writes = self.c.total_changes
        result = self.summarize(pin)
        self.assertEqual(result, json.loads(dump(result)))
        self.assertEqual(result, self.summarize(pin))
        self.assertEqual(writes, self.c.total_changes)
        self.assertEqual(result["status"], "rehearsal")
        self.assertEqual(result["event_id"], "E")
        self.assertTrue(result["limitations"])
        self.assertEqual(result["audit_pins"], [pin])
        task, = result["audits"]
        self.assertEqual(task["feature_id"], "toe_exposure")
        self.assertEqual((task["level"], task["partition"], task["selection"]),
                         ("attribute", "blind", "representative"))
        self.assertEqual(task["prediction_pin"], dep.measurement("E", lock, kind="predictions"))
        self.assertEqual(task["split_pin"], dep.measurement("E", split, kind="split"))
        self.assertIn(dep.observation("E", first), task["draft_pins"])
        self.assertIn(dep.observation("E", decision), task["reference_pins"])
        self.assertEqual(task["disagreements"], [decision])
        self.assertTrue(task["reader_comparisons"][0]["disagreement"])
        self.assertEqual(task["routes"], {"method": 1})
        self.assertEqual(task["errors"], {"toe_exposure-a": "false_absence",
                                         "toe_exposure-b": "false_positive"})
        self.assertEqual(task["positive_count_difference"], 0)
        self.assertEqual(task["scores"]["accuracy"], 0)
        self.assertIsNone(task["scores"]["automated_coverage"])
        self.assertEqual(task["coverage"]["scoring_coverage"], 1)
        self.assertEqual(task["by_group"]["condition"]["diffuse"]["false_absence"], 1)
        self.assertEqual(len(task["strata"]), 2)
        for group in task["strata"]:
            self.assertEqual(group["reference"], {"sources": ["studio"], "visibility": ["clear"]})
            self.assertEqual(group["coverage"]["eligible"], 1)
        self.assertEqual(result["human_work"]["totals"], dict(owner_minutes=1, audit_minutes=4,
                         total_minutes=5, cases=2, batches=1, owner_cases=1))
        self.assertIsNone(task["uncertainty"]["bound"])
        self.assertIn("no_sampling_design", task["uncertainty"]["reasons"])
        self.assertNotIn("token", dump(result))

    def test_omissions_and_unlinked_discovery_do_not_change_the_roster(self):
        split = self.task("toe_exposure")
        self.read(status="not_examined")
        lock = self.freeze(split)
        self.judge("a")
        self.judge("b")
        self.entity("a", "extra")
        extra = self.read(stage="blind", entity_id="extra")
        task, = self.summarize(self.save(lock))["audits"]
        self.assertEqual(task["coverage"]["eligible"], 2)
        self.assertEqual(task["coverage"]["scored"], 0)
        self.assertEqual(task["scores"]["recall"], 0)
        self.assertIsNone(task["scores"]["accuracy"])
        self.assertEqual(task["silent_omissions"], ["toe_exposure-b"])
        self.assertCountEqual(task["omitted"], ["toe_exposure-a", "toe_exposure-b"])
        self.assertEqual(len(task["skipped_slots"]), 2)
        self.assertEqual(task["outside_roster"], [extra])
        self.assertEqual(task["unlinked_blind_revisions"], [extra])
        self.assertIn("incomplete", task["uncertainty"]["reasons"])

    def test_missing_reference_and_abstention(self):
        split = self.task("toe_exposure")
        self.read("a", "indeterminate")
        self.read("b")
        lock = self.freeze(split)
        self.judge("a")
        work = workload("toe_exposure-a", "toe_exposure-b")
        work["toe_exposure-b"].update(adequate_evidence=False, condition="obscured")
        task, = self.summarize(self.save(lock, work=work))["audits"]
        self.assertEqual(task["errors"]["toe_exposure-a"], "withheld_positive")
        self.assertEqual(task["abstained"], ["toe_exposure-a"])
        self.assertEqual(task["scores"]["unverifiable_positives"], 1)
        self.assertIsNone(task["scores"]["precision"])
        self.assertEqual(task["scores"]["recall"], 0)
        self.assertEqual(task["scores"]["reference_statuses"], dict(not_examined=1, present=1))
        self.assertEqual(task["coverage"]["unresolved_references"], 1)
        self.assertEqual(task["coverage"]["draft_answer_coverage"], .5)
        self.assertIn("unresolved_references", task["uncertainty"]["reasons"])
        hidden, = [s for s in task["strata"] if s["condition"] == "obscured"]
        self.assertEqual(hidden["reference"], dict(sources=[], visibility=[]))
        self.assertIsNone(hidden["scores"]["precision"])

    def test_no_eligible_units_and_no_drafts(self):
        lock = self.freeze(self.task("toe_exposure"))
        for look in ("a", "b"):
            self.judge(look, "not_applicable")
        task, = self.summarize(self.save(lock))["audits"]
        self.assertEqual(task["coverage"]["eligible"], 0)
        self.assertIsNone(task["coverage"]["scoring_coverage"])
        self.assertIsNone(task["scores"]["recall"])
        self.assertIsNone(task["percentage_point_difference"])
        self.assertEqual(len(task["eligibility_disagreements"]), 2)
        self.assertIn("empty", task["uncertainty"]["reasons"])
        self.assertEqual(task["labor"]["cases"], 2)

    def test_joint_binary_and_variant_tasks_have_separate_denominators_and_effort(self):
        first, second = self.task("toe_exposure"), self.task("garments_toe_outline")
        for look in ("a", "b"):
            self.read(look)
            self.read(look, feature_id="garments_toe_outline", value="Round" if look == "a" else None)
        locks = m.freeze_joint_predictions(self.c, "E", [first, second], partition="blind", **META)
        for look in ("a", "b"):
            self.judge(look)
            self.judge(look, feature_id="garments_toe_outline", value="Square")
        pins = [self.save(lock, str(i)) for i, lock in enumerate(locks)]
        result = self.summarize(*pins)
        binary, variant = result["audits"]
        self.assertEqual(binary["scores"]["accuracy"], 1)
        self.assertEqual(variant["scores"]["accuracy"], 0)
        self.assertEqual(variant["scores"]["unscorable_predictions"], 1)
        self.assertEqual(variant["coverage"]["scoring_coverage"], .5)
        self.assertEqual(variant["coverage"]["reference_coverage"], 1)
        self.assertNotIn("scores", result)
        self.assertEqual(result["human_work"]["shared_batches"], ["fixture batch"])
        self.assertEqual(result["human_work"]["shared_appearances"], ["a", "b"])
        self.assertIsNone(result["human_work"]["totals"])
        self.assertEqual([a["labor"]["total_minutes"] for a in result["audits"]], [4, 4])

    def test_distinguish_targeted_blind_from_calibration(self):
        split = self.task("toe_exposure", selection="targeted", assignments={
            "a": assignment("a", "calibration"), "b": assignment("b")})
        self.read("a")
        self.read("b")
        calibration = m.freeze_predictions(self.c, "E", split, partition="calibration", **META)
        blind = self.freeze(split)
        self.judge("a")
        self.judge("b")
        one, two = self.summarize(self.save(calibration), self.save(blind, "challenge"))["audits"]
        self.assertEqual((one["partition"], two["partition"]), ("calibration", "blind"))
        self.assertIn("calibration", one["uncertainty"]["reasons"])
        self.assertNotIn("calibration", two["uncertainty"]["reasons"])
        for task in (one, two):
            self.assertIn("targeted", task["uncertainty"]["reasons"])
            self.assertIsNone(task["uncertainty"]["bound"])

    def test_external_allocation_is_unverified_even_with_matching_probabilities(self):
        assignments = {k: assignment(k, family_id="same", family_exposure="unseen") for k in ("a", "b")}
        split = self.task("toe_exposure", assignments=assignments)
        self.read("a")
        self.read("b")
        lock = self.freeze(split)
        self.judge("a")
        self.judge("b")
        pin = self.save(lock)
        frame = {"synthetic": True}
        allocation = dict(event_id="E", assignments=assignments, selection="representative",
                          frame=frame, frame_hash=digest(frame), inclusion_probabilities={"a": 1, "b": 1},
                          groups=[dict(group_id="a", appearances=["a", "b"], split="blind")])
        result = self.summarize(pin, allocation=allocation)
        self.assertEqual(result["design"]["allocation"], allocation)
        task, = result["audits"]
        self.assertEqual(task["uncertainty"]["status"], "withheld")
        self.assertIsNone(task["uncertainty"]["bound"])
        self.assertIn("clustered", task["uncertainty"]["reasons"])
        self.assertIn("unverified_sampling", task["uncertainty"]["reasons"])
        self.assertEqual({g["kind"] for g in task["dependence"]["shared_groups"]}, {"family", "allocation"})
        for changes in (dict(event_id="F"), dict(assignments={}), dict(selection="targeted"),
                        dict(frame_hash="altered"), dict(groups=[]),
                        dict(inclusion_probabilities={"a": True, "b": 1}),
                        dict(inclusion_probabilities={"a": 1, "b": .5})):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.summarize(pin, allocation=dict(allocation, **changes))
        allocation["groups"].clear()
        self.assertEqual(len(result["design"]["allocation"]["groups"]), 1)

    def test_reject_human_prediction_origin(self):
        split = self.task("toe_exposure")
        self.read(origin="human")
        lock = self.freeze(split)
        self.judge()
        with self.assertRaisesRegex(ValueError, "machine or software"):
            self.summarize(self.save(lock))

    def test_complete_look_frame_is_still_descriptive(self):
        roster = self.roster(self.sides("a", "b"), unit="appearance")
        assignments = {k: assignment(k) for k in ("a", "b")}
        split = m.freeze_split(self.c, "E", "both", roster_revision=roster, method="cue-test",
                               assignments=assignments, selection="representative", **META)
        for look in assignments:
            for side in ("left", "right"):
                self.read(look, side=side)
        lock = self.freeze(split)
        for look in assignments:
            for side in ("left", "right"):
                self.judge(look, side=side)
        pin = self.save(lock)
        allocation = dict(assignments=assignments, selection="representative", frame_hash=digest({}),
                          groups=[dict(group_id=k, appearances=[k], split="blind") for k in assignments],
                          inclusion_probabilities={"a": 1, "b": 1})
        self.c.execute("PRAGMA query_only=ON")
        task, = self.summarize(pin, allocation=allocation)["audits"]
        self.assertEqual(len(task["draft_inputs"]), 4)
        self.assertEqual(len(task["matched_views"]), 2)
        self.assertEqual(task["coverage"]["scored"], 2)
        self.assertEqual(task["uncertainty"]["reasons"], ["unverified_sampling"])
        self.assertIsNone(task["uncertainty"]["bound"])

    def test_numeric_endpoint_gap_stays_out_of_scoring_denominator(self):
        feature = "styling_extension"
        split = self.task(feature, region="hem")
        for look in ("a", "b"):
            self.read(look, entity_id="pair-" + look, feature_id=feature, region="hem",
                      value="4 cm below")
        lock = self.freeze(split)
        for look in ("a", "b"):
            self.judge(look, entity_id="pair-" + look, feature_id=feature, region="hem",
                       value="6 cm below")
        work = workload("styling_extension-a", "styling_extension-b")
        work["styling_extension-a"]["matched_endpoints"] = True
        task, = self.summarize(self.save(lock, work=work))["audits"]
        self.assertEqual(task["scores"]["compared"], 1)
        self.assertEqual(task["scores"]["bias"], -2)
        self.assertEqual(task["coverage"]["scoring_coverage"], .5)
        self.assertIsNone(task["scores"]["accuracy"])
        self.assertIn("nonbinary_question", task["uncertainty"]["reasons"])

    def test_stale_references_supersession_and_revoked_permissions(self):
        lock = self.freeze(self.task("toe_exposure"))
        first = self.save(lock)
        self.summarize(first)
        self.judge("a")
        with self.assertRaisesRegex(ValueError, "references"):
            self.summarize(first)
        second = self.save(lock, previous=first["revision"])
        third = self.save(lock, previous=second["revision"])
        with self.assertRaisesRegex(ValueError, "superseded"):
            self.summarize(second)
        self.summarize(third)
        evidence.set_permission(self.c, "E", "studio", "evaluation", "denied",
                                reviewer="permissions", basis="Synthetic", expected_revision=1)
        with self.assertRaisesRegex(ValueError, "evaluation_permission"):
            self.summarize(third)

    def test_ledger_current_check_alone_cannot_certify_saved_score(self):
        lock = self.freeze(self.task("toe_exposure"))
        pin = self.save(lock)
        data = deepcopy(self.detail(pin["revision"])["payload"])
        data["scores"]["accuracy"] = 1
        revision = storage.append(self.c, "E", "audit", "wrong", None, lock, "test", "fixture", data)
        self.assertTrue(self.detail(revision)["current"])
        with self.assertRaisesRegex(ValueError, "replay"):
            self.summarize(dep.measurement("E", revision, kind="audit"))

    def test_only_distinct_typed_audits_and_finite_json_designs(self):
        lock = self.freeze(self.task("toe_exposure"))
        pin = self.save(lock)
        other = self.save(lock, "duplicate")
        for pins in ([], None, (pin,), pin, [pin, pin], [pin, other], [lock],
                     [dict(pin, extra=1)], [dict(pin, event_id="F")], [dict(pin, revision=lock)],
                     [dict(pin, namespace="observation")], [dict(pin, kind="predictions")],
                     [dict(pin, revision=True)], [dict(pin, revision=float(pin["revision"]))]):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                reliability.summarize(self.c, "E", pins, {})
        for design in ([], None, {"independent": True}, {"allocation": None},
                       {"allocation": {1: 1}}, {"allocation": {"data": (1, 2)}},
                       {"allocation": {"x": float("nan")}}):
            with self.subTest(design=design), self.assertRaises(ValueError):
                reliability.summarize(self.c, "E", [pin], design)
