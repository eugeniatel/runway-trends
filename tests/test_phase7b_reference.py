"""Executable operator example. SQLite in memory, synthetic actors, declarations and cues."""

from copy import deepcopy
import json
from unittest.mock import patch

from runway_core import dependencies as dep, evidence, garments, measurement as m, observations as obs, visual
from runway_core.evaluation import reference
from runway_core.measurement import storage
from tests.test_phase5a_measurement import Fixture, META, target
from tests.test_phase5a_review import assignment, workload

OBJECT = "garments_independence"
EDGE = "attachment"


class WholeLook(Fixture):
    def setUp(self):
        super().setUp()
        self.rules[OBJECT] = obs.define_rule(self.c, OBJECT, garments.FEATURES[OBJECT], **META)
        self.permission("allowed", 0)
        self.entity("a", "coat")
        self.inventory = []
        self.links = dict(matcher="matcher", method="edge-check-v1", basis="Synthetic alignment", matches=[])

    def permission(self, decision, previous):
        evidence.set_permission(self.c, "E", "studio", "evaluation", decision, expected_revision=previous,
                                reviewer="operator", basis="Synthetic")

    def task(self, feature, entities):
        self.intake(targets=[target("a", "unspecified", target_id=k, region="whole",
                                    feature=feature, unit="candidate " + k) for k in entities])
        roster = self.roster([dict(target_id=k, entity_id=k) for k in entities],
                             name=feature, feature_id=feature, level="detection")
        return m.freeze_split(self.c, "E", feature, roster_revision=roster, selection="targeted",
                              assignments={"a": assignment("a"), "b": assignment("b", "development", "exposed")},
                              method="cue-test", **META)

    def reading(self, key, stage="draft", status="present", feature=OBJECT, **kw):
        value = "Independent garment" if feature == OBJECT else "physical join"
        return self.read("a", status, entity_id=key, stage=stage, side="unspecified", feature_id=feature,
                         region=kw.pop("region", "whole"), value=value if status == "present" else None, **kw)

    def lock(self, status="present", duplicate=False, attachment=False):
        keys = ["coat"]
        if duplicate:
            self.entity("a", "copy")
            keys.append("copy")
        splits = [self.task(OBJECT, keys)]
        if status is not None:
            for key in keys:
                self.reading(key, status=status)
        if attachment:
            self.entity("a", "button", "component")
            obs.add_relationship(self.c, "E", "joint", EDGE, ["button", "coat"])
            splits.append(self.task(EDGE, ["joint"]))
            self.reading("joint", feature=EDGE)
        revisions = m.freeze_joint_predictions(self.c, "E", splits, partition="blind", **META)
        self.pins = [dep.measurement("E", k, kind="predictions") for k in revisions]
        self.reader()

    def reader(self, name="reader"):
        issued, = m.review_packet(self.c, "E", self.pins[0]["revision"], "a", reviewer=name)
        check = dict(tokens=[issued["token"]], status="complete", reason="Synthetic inspection")
        exposure = dict(appearance="unseen", captures={"c-a": "unseen"}, features={OBJECT: "unseen"},
                        drafts="unseen", scores="unseen", publisher_hints="unseen", other_reviews="unseen",
                        basis="Synthetic prior use")
        if len(self.pins) > 1:
            exposure["features"][EDGE] = "unseen"
        self.inventory.append(dict(appearance_id="a", reviewer=name, whole=check, exposure=exposure,
                                   regions={k: deepcopy(check) for k in visual.ZONES}))

    def blind(self, key, status="present", reader=0, feature=OBJECT, **kw):
        row = self.inventory[reader]
        pin = self.reading(key, "blind", status, feature, author=row["reviewer"], **kw)
        row["regions"]["torso_back"].setdefault("readings", []).append(dep.observation("E", pin))
        return pin

    def adjudicate(self, key="coat", status="present", feature=OBJECT, **kw):
        pin = self.blind(key, status, feature=feature, **kw)
        return self.reading(key, "adjudication", status, feature, inputs=[pin], **kw)

    def link(self, key, revision, task=0):
        self.links["matches"].append(dict(prediction=self.pins[task], unit_id=key,
                                          reference=dep.observation("E", revision) if revision else None,
                                          reason="Aligned synthetic edge"))

    def report(self):
        return reference.reconcile(self.c, "E", self.pins, self.inventory, self.links)

    def result_task(self):
        return self.report()["tasks"][0]

    def scores(self):
        return self.result_task()["complete_scope"]

    def test_reference_only_object_and_unchanged_phase5(self):
        self.lock()
        self.link("coat", self.adjudicate())
        self.assertEqual(self.scores()["recall"], 1)
        self.entity("a", "belt")
        extra = self.adjudicate("belt")
        report = self.report()
        task, = report["tasks"]
        self.assertEqual(task["complete_scope"]["recall"], 0.5)
        self.assertEqual(task["complete_scope"]["precision"], 1)
        self.assertEqual(task["missed"][0]["evidence"], [dep.observation("E", extra)])
        self.assertEqual(len(task["off_roster"]), 1)
        self.assertEqual(task["phase5"]["units"], 1)
        audit = m.audit(self.c, "E", self.pins[0]["revision"], workload=workload("coat"))
        self.assertEqual(audit["scores"]["eligible"], 1)
        self.assertEqual(audit["decisions"], task["phase5"]["decisions"])

    def test_duplicate_proposals_and_multiple_regions_one_physical_item(self):
        self.lock(duplicate=True)
        item = self.adjudicate()
        other_region = self.adjudicate(region="back")
        self.link("copy", item)
        self.link("coat", item)
        task = self.result_task()
        self.assertEqual(task["duplicate_proposals"], [dict(unit_id="copy", counted_unit="coat")])
        score = task["complete_scope"]
        self.assertEqual((score["reference_positives"], score["detected"], score["precision"]), (1, 1, 0.5))
        self.links["matches"][0]["reference"] = dep.observation("E", other_region)
        with self.assertRaisesRegex(ValueError, "scope"):
            self.report()

    def test_incomplete_sweep_undeclared_object_and_pending_discoveries(self):
        self.lock()
        self.link("coat", self.adjudicate())
        self.entity("a", "bag")
        self.adjudicate("bag")
        row = self.inventory[0]
        row["regions"]["torso_back"]["readings"].pop()
        del row["regions"]["nails"]
        row["regions"]["regional_hair"].update(status="not_observable")
        row["pending"] = ["Unresolved trim"]
        report = self.report()
        self.assertEqual({g["issue"] for g in report["coverage"]["gaps"]},
                         {"pending_discovery", "undeclared_reading", "not_examined", "not_observable"})
        self.assertIsNone(self.scores()["recall"])
        self.assertIsNone(self.scores()["precision"])
        self.inventory = []
        self.assertIsNone(self.scores()["recall"])

    def test_prior_or_unknown_exposure_and_foreign_tokens(self):
        self.lock()
        self.link("coat", self.adjudicate())
        reader = self.inventory[0]
        for key in ("drafts", "scores", "publisher_hints", "other_reviews", "appearance"):
            reader["exposure"][key] = "exposed"
            self.assertIsNone(self.scores()["recall"])
            reader["exposure"][key] = "unseen"
        reader["exposure"]["captures"] = {}
        self.assertIsNone(self.scores()["precision"])
        self.reader("other")
        reader["whole"]["tokens"] = self.inventory[1]["whole"]["tokens"]
        with self.assertRaisesRegex(ValueError, "token"):
            self.report()

    def test_stale_permissions_even_after_restore(self):
        self.lock()
        self.link("coat", self.adjudicate())
        for rev, state in enumerate(("denied", "allowed"), 1):
            self.permission(state, rev)
            with self.assertRaisesRegex(ValueError, "evaluation_permission"):
                self.report()

    def test_negative_needs_reference_and_false_absence_is_a_miss(self):
        self.lock(status="absent")
        task = self.result_task()
        self.assertEqual(task["unsupported_negatives"], ["coat"])
        self.assertIsNone(task["complete_scope"]["recall"])
        self.link("coat", self.adjudicate())
        self.assertEqual(self.result_task()["contradicted_negatives"], ["coat"])
        self.assertEqual(self.scores()["recall"], 0)
        self.assertIsNone(self.scores()["precision"])

    def test_unresolved_and_reopened_reference(self):
        self.lock()
        self.link("coat", self.adjudicate())
        self.reader("peer")
        self.blind("coat", "absent", reader=1)
        task = self.result_task()
        self.assertEqual(task["cases"][0]["issue"], "outstanding_review")
        self.assertTrue(task["cases"][0]["disagreements"])
        self.assertIsNone(task["complete_scope"]["precision"])

    def test_off_roster_blind_only_and_unresolved_adjudication_block_rates(self):
        self.lock()
        self.link("coat", self.adjudicate())
        self.entity("a", "edge")
        blind = self.blind("edge", status="indeterminate")
        task = self.result_task()
        self.assertEqual(task["cases"][-1]["issue"], "missing_adjudication")
        self.assertIsNone(task["complete_scope"]["recall"])
        self.reading("edge", "adjudication", "indeterminate", inputs=[blind])
        task = self.result_task()
        self.assertEqual(task["cases"][-1]["issue"], "indeterminate")
        self.assertIsNone(task["complete_scope"]["precision"])

    def test_proposer_cannot_adjudicate_an_unproposed_item(self):
        self.lock()
        self.entity("a", "bag")
        pin = self.blind("bag")
        self.reading("bag", "adjudication", author="model", inputs=[pin])
        with self.assertRaisesRegex(ValueError, "draft contributor"):
            self.report()

    def test_withheld_positive_and_unscorable_reference(self):
        self.lock(status="indeterminate")
        self.adjudicate()
        self.assertEqual(self.result_task()["matching"][0]["decision"], "abstain")
        self.assertEqual(self.scores()["recall"], 0)
        self.entity("a", "sheet")
        pin = self.blind("sheet")
        self.read("a", entity_id="sheet", stage="adjudication", feature_id=OBJECT, region="whole",
                  side="unspecified", inputs=[pin], value="unrecognized identity")
        self.assertIsNone(self.scores()["recall"])

    def test_attachment_without_frozen_task_is_preserved_outside_object_score(self):
        self.lock()
        self.link("coat", self.adjudicate())
        self.entity("a", "tab", "component")
        obs.add_relationship(self.c, "E", "second", EDGE, ["coat", "tab"])
        pin = self.adjudicate("second", feature=EDGE)
        self.inventory[0]["exposure"]["features"][EDGE] = "unseen"
        report = self.report()
        self.assertEqual(report["outside_tasks"][0]["adjudication"], dep.observation("E", pin))
        self.assertEqual(report["tasks"][0]["complete_scope"]["reference_positives"], 1)

    def test_reject_mixed_partitions_and_different_freezes(self):
        self.intake(targets=[target(look, "unspecified", target_id=look, region="whole",
                                    feature=OBJECT, unit="candidate") for look in ("a", "b")])
        roster = self.roster([dict(target_id=k, entity_id="shoe-" + k) for k in ("a", "b")],
                             feature_id=OBJECT, level="detection")
        plan = m.freeze_split(self.c, "E", "two", roster_revision=roster, selection="targeted",
                              assignments={"a": assignment("a"), "b": assignment("b", "calibration")},
                              method="cue-test", **META)
        locks = [m.freeze_predictions(self.c, "E", plan, partition=p, **META) for p in ("blind", "calibration")]
        self.pins = [dep.measurement("E", k, kind="predictions") for k in locks]
        with self.assertRaisesRegex(ValueError, "joint freeze"):
            self.report()

    def test_explicit_adjudication_preserves_disagreement(self):
        self.lock()
        self.reader("peer")
        pins = [self.blind("coat"), self.blind("coat", "absent", reader=1)]
        result = self.reading("coat", "adjudication", inputs=pins)
        self.link("coat", result)
        task = self.result_task()
        self.assertEqual(task["cases"][0]["disagreements"], [[dep.observation("E", i) for i in pins]])
        self.assertEqual(task["complete_scope"]["recall"], 1)

    def test_only_blind_inputs_and_distinct_roles(self):
        self.lock()
        key = self.detail(self.pins[0]["revision"])["payload"]["inputs"][0]["revision_id"]
        assisted = self.reading("coat", "assisted", inputs=[key])
        self.reading("coat", "adjudication", inputs=[assisted])
        with self.assertRaisesRegex(ValueError, "blind"):
            self.report()

    def test_matcher_draft_and_reviewer_conflicts(self):
        self.lock()
        self.link("coat", self.adjudicate())
        for contributor in ["reader", "model", "adjudication"]:
            self.links["matcher"] = contributor
            with self.assertRaisesRegex(ValueError, "[Mm]atcher"):
                self.report()

    def test_missed_attachment_does_not_add_physical_item(self):
        self.lock(attachment=True)
        self.link("coat", self.adjudicate())
        self.link("joint", self.adjudicate("joint", feature=EDGE), 1)
        self.entity("a", "tab", "component")
        obs.add_relationship(self.c, "E", "second", EDGE, ["coat", "tab"])
        second = self.adjudicate("second", feature=EDGE)
        objects, junctions = self.report()["tasks"]
        self.assertEqual(objects["complete_scope"]["recall"], 1)
        self.assertEqual(junctions["complete_scope"]["recall"], 0.5)
        self.assertEqual(junctions["cases"][1]["participants"], ["coat", "tab"])
        self.links["matches"][1]["reference"] = dep.observation("E", second)
        with self.assertRaisesRegex(ValueError, "scope"):
            self.report()

    def test_skipped_and_no_positive_denominator(self):
        self.lock(status=None)
        self.assertIsNone(self.scores()["recall"])
        self.adjudicate()
        self.assertEqual(self.scores()["recall"], 0)
        self.assertEqual(self.result_task()["matching"][0]["outcome"], "not_examined")

    def test_direct_side_task_does_not_imply_a_physical_item(self):
        roster = self.roster(self.targets(target("a")))
        plan = m.freeze_split(self.c, "E", "side", roster_revision=roster, selection="targeted",
                              assignments={"a": assignment("a"), "b": assignment("b", "development", "exposed")},
                              method="cue-test", **META)
        self.read()
        key = m.freeze_predictions(self.c, "E", plan, partition="blind", **META)
        self.pins = [dep.measurement("E", key, kind="predictions")]
        self.reader()
        row = self.inventory[0]
        row["exposure"]["features"] = {"toe_exposure": "unseen"}
        for side in ("left", "right"):
            blind = self.read(side=side, stage="blind", author="reader")
            row["regions"]["ankles_feet"].setdefault("readings", []).append(dep.observation("E", blind))
            decision = self.read(side=side, stage="adjudication", inputs=[blind])
            if side == "left":
                self.link("a-left", decision)
        scores = self.scores()
        self.assertEqual((scores["unit"], scores["recall"]), ("wearer_side", 0.5))

    def test_unverified_link_is_not_a_confirmed_miss(self):
        self.lock()
        self.adjudicate()
        task = self.result_task()
        self.assertIsNone(task["complete_scope"]["recall"])
        self.assertEqual(task["missed"], [])
        self.assertEqual(len(task["unmatched_references"]), 1)

    def test_wrong_pins_stale_method_and_link(self):
        self.lock()
        ok = self.pins[0]
        key = ok["revision"]
        for bad in ([], [ok, ok], [key], [dep.measurement("E", key)], [dep.observation("E", key)],
                    [dict(ok, revision=True)], [dict(ok, event_id="B")], [dict(ok, extra=True)]):
            self.pins = bad
            with self.assertRaises(ValueError):
                self.report()
        self.pins = [ok]
        with patch.dict(storage.METHODS, predictions="changed"):
            with self.assertRaisesRegex(ValueError, "method"):
                self.report()
        self.link("coat", self.blind("coat"))
        with self.assertRaisesRegex(ValueError, "adjudication"):
            self.report()

    def test_read_only_json_no_media_or_packet_secrets(self):
        self.lock()
        self.link("coat", self.adjudicate())
        before = deepcopy(self.inventory), self.c.total_changes
        self.c.execute("PRAGMA query_only=ON")
        report = self.report()
        self.assertEqual(report["status"], "rehearsal")
        self.assertTrue(report["operator_only"])
        self.assertEqual((self.inventory, self.c.total_changes), before)
        encoded = json.dumps(report, allow_nan=False, sort_keys=True)
        self.assertEqual(json.loads(encoded), self.report())
        self.assertNotIn(self.inventory[0]["whole"]["tokens"][0], encoded)
        self.assertNotIn("locator", encoded)
