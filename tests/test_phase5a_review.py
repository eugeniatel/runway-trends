"""Test rehearsal plumbing with invented contributors, permissions and labels only."""

from runway_core import evidence, measurement as m, observations as obs
from tests.test_phase5a_measurement import Fixture, META, target


def assignment(look, split="blind", exposure="unseen", **kw):
    return dict(dict(split=split, exposure=exposure, basis="Synthetic exposure ledger",
                     captures={"c-" + look: exposure}), **kw)


def workload(*ids):
    return {key: dict(adequate_evidence=True, audit_minutes=2, owner_minutes=0,
                      condition="fixture light", batch="fixture batch") for key in ids}


class Rehearsal(Fixture):
    def setUp(self):
        super().setUp()
        self.r = self.roster(self.targets(target("a"), target("b")))

    def rights(self, decision="allowed", previous=0):
        evidence.set_permission(self.c, "E", "studio", "evaluation", decision,
                                reviewer="permission-test", basis="Fixture only", expected_revision=previous)

    def split(self, assignments=None, **kw):
        if assignments is None:
            assignments = {key: assignment(key) for key in ("a", "b")}
        args = dict(META, roster_revision=self.r, selection="representative", method="cue-test")
        args.update(kw)
        return m.freeze_split(self.c, "E", args.pop("name", "plan"), assignments=assignments, **args)

    def lock(self, plan, partition="blind"):
        return m.freeze_predictions(self.c, "E", plan, partition=partition, **META)

    def audit(self, frozen, work=None):
        if work is None:
            work = workload("a-left", "b-left")
        return m.audit(self.c, "E", frozen, workload=work)

    def test_exposure_family_and_sequence_leaks(self):
        a, b = assignment("a", "development", "exposed"), assignment("b")
        for assignments, flags in [
            ({"a": a}, {}),
            ({"a": a, "b": assignment("b", exposure="unknown")}, {}),
            ({"a": a, "b": dict(b, captures={"c-b": "exposed"})}, {}),
            ({"a": a, "b": dict(b, captures={"other": "unseen"})}, {}),
            ({"a": a, "b": b}, dict(unseen_designs=True)),
            ({"a": dict(a, family_id="g", family_exposure="exposed"),
              "b": dict(b, family_id="g", family_exposure="unseen")}, dict(unseen_designs=True)),
            ({"a": a, "b": b}, dict(whole_sequences={"event": ["a", "b"]})),
            ({"a": a, "b": b}, dict(whole_sequences={"event": ["a"]})),
            ({"a": a, "b": b}, dict(selection="convenience")),
        ]:
            with self.subTest(assignments=assignments, flags=flags), self.assertRaises(ValueError):
                self.split(assignments, **flags)
        plan = self.split({"a": a, "b": b}, whole_sequences={"first": ["a"], "second": ["b"]})
        self.assertTrue(self.detail(plan)["current"])
        with self.assertRaisesRegex(ValueError, "prior exposure"):
            self.split(name="recycle")

    def test_shared_frame_or_capture_sequence_cannot_cross_splits(self):
        split = {"a": assignment("a", "calibration"), "b": assignment("b")}
        self.intake(slots=[dict(slot_id="group", source_id="studio", kind="photo", capture_id="shared",
                              locator="urn:shared", views=[dict(view_id="first", subject_id="one"),
                                                          dict(view_id="second", subject_id="two")])])
        for view, look in [("first", "a"), ("second", "b")]:
            evidence.review(self.c, "E", view, "matched", look, reviewer="align",
                            basis="Synthetic group", expected_revision=0)
            split[look]["captures"]["shared"] = "unseen"
        with self.assertRaisesRegex(ValueError, "crosses partitions"):
            self.split(split)
        self.intake(captures=[dict(capture_id="c-" + k, sequence_id="same", basis="fixture")
                              for k in ("a", "b")])
        with self.assertRaisesRegex(ValueError, "sequence crosses"):
            self.split(split)

    def test_calibration_and_blind_partitions_distinct_and_locked(self):
        self.rights()
        p = self.split({"a": assignment("a", "calibration"), "b": assignment("b")}, selection="targeted")
        self.read("a", "absent")
        lock = self.lock(p, "calibration")
        other = self.lock(p)
        self.assertEqual(self.detail(lock)["payload"]["decisions"], {"a-left": "absent"})
        self.assertEqual(self.detail(other)["payload"]["decisions"], {"b-left": "not_examined"})
        self.assertEqual(self.detail(lock)["payload"]["selection"], "targeted")
        with self.assertRaises(ValueError):
            self.lock(p, "calibration")
        with self.assertRaises(ValueError):
            m.review_packet(self.c, "E", lock, "b", reviewer="new")
        with self.assertRaises(ValueError):
            self.split(name="reused")

    def test_required_permissions_and_opaque_whole_look_packets(self):
        p = self.split()
        with self.assertRaises(PermissionError):
            self.lock(p)
        self.rights()
        self.read()
        lock = self.lock(p)
        with self.assertRaises(ValueError):
            m.review_packet(self.c, "E", lock, "a", reviewer="model")
        packet = m.review_packet(self.c, "E", lock, "a", reviewer="reader")
        self.assertEqual([set(row) for row in packet], [{"token"}])
        self.assertEqual(obs.packet_key(self.c, "E", "a", reviewer="reader")[0]["token"],
                         packet[0]["token"])
        self.rights("denied", 1)
        self.assertIn("evaluation_permission", self.detail(lock)["invalid"])
        with self.assertRaises(ValueError):
            m.review_packet(self.c, "E", lock, "a", reviewer="second")
        self.rights("allowed", 2)
        self.assertFalse(self.detail(lock)["current"])

    def test_method_mismatch_and_open_reference_rejected(self):
        p = self.split()
        self.rights()
        initial = self.read(method="other-v1")
        with self.assertRaisesRegex(ValueError, "Draft method"):
            self.lock(p)
        self.read(previous=initial)
        obs.blind_packet(self.c, "E", "b", reviewer="early")
        with self.assertRaisesRegex(ValueError, "before opening"):
            self.lock(p)

    def test_false_absence_omission_and_unproposed_discovery(self):
        p = self.split()
        self.rights()
        old = self.read("a", "absent")
        lock = self.lock(p)
        self.read("a", "present", previous=old)
        self.read("b", "present")
        for look in ("a", "b"):
            self.judge(look)
        self.entity("a", "extra")
        extra = self.read(stage="blind", entity_id="extra")
        work = workload("a-left", "b-left")
        work["a-left"]["owner_minutes"] = 1
        audit = self.audit(lock, work)
        score = audit["scores"]
        self.assertEqual(audit["decisions"], {"a-left": "absent", "b-left": "not_examined"})
        self.assertEqual(audit["unlinked_blind_revisions"], [extra])
        self.assertEqual(audit["outside_roster"], [extra])
        self.assertEqual((score["missed_positives"], score["recall"]), (2, 0))
        self.assertEqual((score["contradicted_absences"], score["false_absence"]), (1, 1))
        self.assertEqual(audit["omitted"], ["b-left"])
        self.assertEqual((score["inspection_completion"], score["draft_answer_coverage"]), (0.5, 0.5))
        self.assertIsNone(score["automated_coverage"])
        self.assertIsNone(score["precision"])
        self.assertEqual(audit["labor"], dict(audit_minutes=4, owner_minutes=1, total_minutes=5,
                                            cases=2, owner_cases=1, batches=1))
        self.assertEqual(audit["percentage_point_difference"], -100)
        self.assertNotIn("objectives", score)
        self.assertEqual(m.objectives()["item_presence_precision_min"], 0.99)

    def test_withholding_unverifiable_and_missing_reference(self):
        p = self.split()
        self.rights()
        self.read("a", "indeterminate")
        self.read("b", "absent")
        lock = self.lock(p)
        self.judge("a")
        work = workload("a-left", "b-left")
        work["b-left"].update(adequate_evidence=False, condition="hidden")
        result = self.audit(lock, work)
        score = result["scores"]
        self.assertEqual(score["inspection_completion"], 1)
        self.assertEqual(result["errors"]["a-left"], "withheld_positive")
        self.assertEqual(score["unverifiable_absences"], 1)
        self.assertIsNone(score["false_absence"])
        self.assertIsNone(result["positive_count_difference"])
        self.assertEqual(result["by_group"]["condition"]["hidden"]["evidence_coverage"], 0)
        self.assertEqual(len(result["by_group"]["reference_sources"]), 2)
        work["a-left"]["owner_minutes"] = -1
        with self.assertRaises(ValueError):
            self.audit(lock, work)
        with self.assertRaises(ValueError):
            self.audit(lock, {})

    def test_reference_not_applicable_and_no_estimate(self):
        p = self.split()
        self.rights()
        lock = self.lock(p)
        for look in ("a", "b"):
            self.judge(look, "not_applicable")
        result = self.audit(lock)
        self.assertEqual(result["eligibility_disagreements"], ["a-left", "b-left"])
        self.assertEqual(result["scores"]["eligible"], 0)
        self.assertIsNone(result["scores"]["recall"])
        self.assertIsNone(result["scores"]["draft_answer_coverage"])
        self.assertEqual(result["labor"]["cases"], 2)

    def test_assisted_adjudication_cannot_be_an_independent_reference(self):
        p = self.split()
        self.rights()
        draft = self.read()
        lock = self.lock(p)
        assisted = self.read(stage="assisted", inputs=[draft])
        self.read(stage="adjudication", inputs=[assisted])
        with self.assertRaisesRegex(ValueError, "blind readings"):
            self.audit(lock)

    def test_draft_author_cannot_adjudicate_own_holdout(self):
        p = self.split()
        self.rights()
        self.read()
        lock = self.lock(p)
        reader = self.read(stage="blind")
        self.read(stage="adjudication", author="model", inputs=[reader])
        with self.assertRaisesRegex(ValueError, "draft contributor"):
            self.audit(lock)

    def test_bilateral_review_with_partial_negative_and_unseen_slot(self):
        bindings = [dict(target_id=look + "-left", entity_id="shoe-" + look) for look in ("a", "b")]
        bindings.append(dict(appearance_id="a", side="right", entity_id="shoe-a"))
        r = self.roster(bindings, unit="appearance", name="whole-looks")
        p = self.split(roster_revision=r)
        self.rights()
        self.read("a", "absent")
        self.read("b")
        lock = self.lock(p)
        self.judge("a", "absent")
        self.judge("a", side="right")
        self.judge("b")
        result = self.audit(lock, workload("a", "b"))
        self.assertEqual(result["scores"]["eligible"], 2)
        self.assertEqual(result["scores"]["recall"], 0.5)
        self.assertEqual(result["omitted"], ["a"])
        self.assertEqual(result["silent_omissions"], [])
        self.assertEqual(len(result["skipped_slots"]), 2)
        self.assertIsNone(result["scores"]["false_absence"])

    def test_equal_counts_mask_misplaced_positives(self):
        p = self.split()
        self.rights()
        self.read("a", "present")
        self.read("b", "absent")
        lock = self.lock(p)
        self.judge("a", "absent")
        self.judge("b", "present")
        result = self.audit(lock)
        self.assertEqual(result["positive_count_difference"], 0)
        self.assertEqual(result["scores"]["accuracy"], 0)
        self.assertEqual(result["error_counts"], {"false_absence": 1, "false_positive": 1})

    def test_silent_omission_distinct_from_explicit_skip(self):
        p = self.split()
        self.rights()
        self.read("a", "not_examined")
        lock = self.lock(p)
        result = self.audit(lock)
        self.assertEqual(set(result["omitted"]), {"a-left", "b-left"})
        self.assertEqual(result["silent_omissions"], ["b-left"])

    def test_adjudication_disagreement_and_live_invalidation(self):
        p = self.split()
        self.rights()
        lock = self.lock(p)
        first = self.read(stage="blind", author="first")
        second = self.read(stage="blind", author="second", status="absent")
        final = self.read(stage="adjudication", inputs=[first, second])
        audit = m.save_audit(self.c, "E", "audit", predictions_revision=lock,
                             workload=workload("a-left", "b-left"), **META)
        self.assertEqual(self.detail(audit)["payload"]["disagreements"], [final])
        self.judge("b")
        self.assertEqual(self.detail(audit)["invalid"], ["references"])
        self.assertTrue(self.detail(lock)["current"])
        self.match("b", "disputed", 1)
        self.assertIn("parent.evidence", self.detail(lock)["invalid"])
        with self.assertRaises(ValueError):
            self.audit(lock)
