"""Atomic multi-question freezes, immutable provenance and simulated reviewers only."""

from unittest.mock import patch

from runway_core import evidence, measurement as m, observations as obs, runs
from runway_core.measurement import review
from tests.test_phase4a_visual import EVENT, VisualCase
from tests.test_phase5a_measurement import META, target
from tests.test_phase5a_review import assignment, workload
from tests.test_phase5f_scoring import ReviewCase


class Joint(ReviewCase):
    def joint(self, *tasks):
        return review.freeze_joint_predictions(self.c, "E", tasks, partition="blind", **META)

    def test_common_lock_no_additions_and_independent_history(self):
        toe = self.task("toe_exposure")
        division = self.task("toe_division")
        late = self.task("garments_toe_outline")
        self.read(value="Peep aperture")
        self.read(feature_id="toe_division")
        a, b = self.joint(toe, division)
        one, two = [self.detail(r)["payload"] for r in (a, b)]
        self.assertEqual(one["joint_split_revisions"], [toe, division])
        self.assertEqual(one["prior_revision"], two["prior_revision"])
        self.assertEqual(one["answers"]["toe_exposure-a"]["value"], "Peep aperture")
        for lock in (a, b):
            packet = m.review_packet(self.c, "E", lock, "a", reviewer="blind")
            self.assertEqual([set(row) for row in packet], [{"token"}])
        for tasks in [(toe,), (toe, division), (late,)]:
            with self.assertRaisesRegex(ValueError, "prior exposure"):
                self.joint(*tasks)
        self.judge(value="Fully open front")
        self.judge(feature_id="toe_division", status="absent")
        result = self.audit(a)
        self.assertEqual(result["scores"]["accuracy"], 1)
        self.assertEqual(result["scores"]["variant_disagreements"], 1)
        self.assertEqual(self.audit(b)["scores"]["accuracy"], 0)
        key = m.save_audit(self.c, "E", "audit", predictions_revision=a, workload=result["workload"], **META)
        self.assertEqual(self.detail(key)["payload"], result)
        self.judge("b")
        self.assertEqual(self.detail(key)["invalid"], ["references"])
        self.assertEqual(self.detail(key)["payload"], result)
        self.assertTrue(self.detail(a)["current"])
        self.match("a", "disputed", 1)
        self.assertFalse(self.detail(b)["current"])
        self.assertEqual(self.detail(b)["payload"], two)

    def test_joint_failure_rolls_back_and_rejects_prior_packets(self):
        a, b = self.task("toe_exposure"), self.task("toe_division")
        previous = self.read(feature_id="toe_division", method="other")
        with self.assertRaisesRegex(ValueError, "Draft method"):
            self.joint(a, b)
        self.assertEqual(m.history(self.c, "E", kind="predictions"), [])
        self.read(feature_id="toe_division", previous=previous)
        obs.blind_packet(self.c, "E", "b", reviewer="premature")
        with self.assertRaisesRegex(ValueError, "before opening"):
            self.joint(a, b)
        self.assertEqual(m.history(self.c, "E", kind="predictions"), [])

    def test_reject_different_samples_targeted_and_representative(self):
        a = self.task("toe_exposure")
        b = self.task("toe_division", selection="targeted")
        c = self.task("garments_toe_outline", assignments={
            "a": assignment("a", "calibration"), "b": assignment("b")})
        for tasks in ((a, b), (a, c), (a, a), ()):
            with self.assertRaises(ValueError):
                self.joint(*tasks)
        result = self.audit(self.freeze(b))
        self.assertEqual(result["selection"], "targeted")
        self.assertEqual(result["scores"]["selection"], "targeted")

    def test_against_recycling_after_supersession(self):
        a, b = self.task("toe_exposure"), self.task("toe_division")
        frozen, other = self.joint(a, b)
        self.roster(name="toe_exposure", previous=self.detail(frozen)["payload"]["roster_revision"])
        self.assertFalse(self.detail(frozen)["current"])
        self.assertTrue(self.detail(other)["current"])
        with self.assertRaisesRegex(ValueError, "prior exposure"):
            self.task("garments_toe_outline")

    def test_nonhuman_blind_reference(self):
        lock = self.freeze(self.task("toe_exposure"))
        pin = self.read(stage="blind", origin="unspecified")
        self.read(stage="adjudication", inputs=[pin])
        with self.assertRaisesRegex(ValueError, "human"):
            self.audit(lock)

    def test_nonhuman_adjudication(self):
        lock = self.freeze(self.task("toe_exposure"))
        self.judge(origin="unspecified")
        with self.assertRaisesRegex(ValueError, "human"):
            self.audit(lock)

    def test_cross_task_proposer_cannot_adjudicate(self):
        a, b = self.task("toe_exposure"), self.task("toe_division")
        self.read(feature_id="toe_division", author="proposer")
        lock, _ = self.joint(a, b)
        pin = self.read(stage="blind")
        self.read(stage="adjudication", author="proposer", inputs=[pin])
        with self.assertRaisesRegex(ValueError, "draft contributor"):
            self.audit(lock)

    def test_previously_open_capture_after_reassignment(self):
        obs.blind_packet(self.c, "E", "a", reviewer="early")
        evidence.review(self.c, "E", "v-a", "matched", "b", reviewer="align",
                        basis="Synthetic correction", expected_revision=1)
        with self.assertRaisesRegex(ValueError, "before opening"):
            self.task("toe_exposure", assignments={
                "a": assignment("a", "development", "exposed", captures={}),
                "b": assignment("b", captures={"c-a": "unseen", "c-b": "unseen"})})

    def test_exposed_capture_sequence_after_change_of_match(self):
        self.task("toe_exposure", assignments={
            "a": assignment("a", "development", "exposed"), "b": assignment("b")})
        self.match("a", "disputed", 1)
        self.intake(captures=[dict(capture_id="c-" + k, sequence_id="same", basis="fixture")
                              for k in ("a", "b")])
        with self.assertRaisesRegex(ValueError, "prior exposure"):
            self.task("toe_division", assignments={
                "a": assignment("a", "development", "exposed", captures={}), "b": assignment("b")})


class Versions(ReviewCase):
    def run_id(self, case, *, code="build-one", prompts="a", model="fixture", register="rules"):
        return runs.start(self.c, dict(collection="E", scope=case, input_version="input-" + case,
                          software_version=code, method_version="Edition 5", sources={"views": case},
                          models={"adapter": model}, settings={"prompts": prompts, "register": register},
                          steps=["fixture"]))

    def test_different_inputs_one_procedure_and_legacy_rows(self):
        split = self.task("toe_exposure")
        ids = [self.run_id(k) for k in ("a", "b")]
        for key, pin in zip(("a", "b"), ids):
            self.read(key, run_id=pin, value="Peep aperture")
        original = review.inputs

        def legacy(*args):
            rows = original(*args)
            for row in rows:
                for field in ("value", "qualifier", "run_id", "alternatives", "uncertainty"):
                    del row[field]
            return rows

        with patch.object(review, "inputs", legacy):
            lock = self.freeze(split)
        data = self.detail(lock)["payload"]
        self.assertEqual(set(data["draft_procedure"]["runs"]), set(ids))
        self.assertEqual(data["inputs"][0]["run_id"], ids[0])
        self.assertEqual(data["inputs"][0]["value"], "Peep aperture")
        self.assertEqual(data["draft_procedure"]["version"]["software_version"], "build-one")
        self.assertEqual(data["draft_procedure"]["version"]["prompts"], "a")

    def test_mixed_versions_rejected_even_with_same_method_label(self):
        split = self.task("toe_exposure")
        self.read("a", run_id=self.run_id("a"))
        previous = None
        for setting in (dict(code="build-two"), dict(prompts="b"), dict(model="other"),
                        dict(register="changed"), None):
            with self.subTest(setting=setting):
                run = self.run_id("b", **setting) if setting else None
                previous = self.read("b", run_id=run, previous=previous)
                with self.assertRaisesRegex(ValueError, "Mixed draft procedure"):
                    self.freeze(split)
        self.assertEqual(m.history(self.c, "E", kind="predictions"), [])


class VisualPins(VisualCase):
    def visual_split(self, *, rematch=False):
        self.allow("gallery", "evaluation")
        state = self.execute()
        draft = obs.detail(self.db, EVENT, state["completed"]["verification"]["drafts"]["left"])
        if rematch:
            self.match("context", rev=1, decision="disputed")
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), targets=[target("a")]))
        roster = m.freeze_roster(self.db, EVENT, "toes", feature_id="toe_exposure",
                                 rule_revision=self.versions["toe_exposure"], scope="fixture",
                                 level="attribute", bindings=[dict(target_id="a-left", entity_id="shoe")],
                                 **META)
        capture = self.db.execute(
            "SELECT capture_id FROM evidence_current_matches WHERE view_id='front'").fetchone()[0]
        assignments = {"a": assignment("a", captures={capture: "unseen"}),
                       "b": assignment("b", "development", "unknown", captures={})}
        split = m.freeze_split(self.db, EVENT, "plan", roster_revision=roster, assignments=assignments,
                               selection="targeted", method=draft["method"], **META)
        return state, split

    def test_disputed_context_view_outside_frozen_packet(self):
        self.extra("context")
        _, split = self.visual_split(rematch=True)
        with self.assertRaisesRegex(ValueError, "outside the frozen evaluation packet"):
            m.freeze_predictions(self.db, EVENT, split, partition="blind", **META)

    def test_visual_verification_checkpoint_and_opaque_input_versions(self):
        state, split = self.visual_split()
        frozen = m.freeze_predictions(self.db, EVENT, split, partition="blind", **META)
        data = m.detail(self.db, EVENT, frozen)["payload"]
        version = data["draft_procedure"]["version"]
        self.assertEqual(version["models"], state["manifest"]["models"])
        self.assertEqual(version["prompts"], state["manifest"]["settings"]["prompts"])
        self.assertEqual(version["software_version"], state["manifest"]["software_version"])
        self.assertEqual(data["inputs"][0]["run_id"], state["run_id"])
        self.assertEqual(data["inputs"][0]["input_views"], [{"view_id": "front", "match_revision": 1}])
        self.assertEqual(data["answers"]["a-left"]["value"], "Peep aperture")
