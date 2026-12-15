"""A break in a synthetic video may be discovered after observation and review."""

import unittest
from unittest.mock import patch

from runway_core import dependencies as dep, evidence, inspection, measurement, observations, visual
from tests.test_phase4a_visual import EVENT
from tests.test_phase5a_measurement import META, target
from tests import test_phase5e_evidence
from tests.test_phase5e_evidence import GLOSS, link
from tests.test_phase5g_dependencies import FIELDS


class TemporalSupport(unittest.TestCase):
    def setUp(self):
        self.case = test_phase5e_evidence.Proposals()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.db = self.case.db

    def test_late_cut_withdraws_only_the_affected_reading_and_dependents(self):
        f = self.case
        f.sample("first", 100)
        f.sample("last", 120)
        f.plan_beauty(GLOSS, ["v2", "v3"])
        f.plan_beauty("beauty_lip_fill", ["v2", "v3"])
        evidence.intake(self.db, dict(event=dict(event_id=EVENT), targets=[
            target("a", "central", feature=GLOSS, region="lower_lip", unit="lip")]))
        roster = measurement.freeze_roster(
            self.db, EVENT, "gloss", feature_id=GLOSS, rule_revision=f.versions[GLOSS],
            scope="synthetic", level="attribute",
            bindings=[dict(target_id="a-central", entity_id="lip")], **META)
        state = f.execute()
        drafts = state["completed"]["verification"]["drafts"]
        links = [link("first"), link("last")]
        review = f.draft(GLOSS, links, stage="assisted", author="reader", origin="human",
                         inputs=[drafts[GLOSS]])
        judged = f.draft(GLOSS, links, stage="adjudication", author="judge", origin="human",
                         inputs=[review])
        count = measurement.measure(self.db, EVENT, "count", roster_revision=roster, **META)
        raw = dep.derive(self.db, EVENT, "finding", "reading",
                         inputs=[dep.observation(EVENT, judged)], **FIELDS)
        finding = dep.derive(self.db, EVENT, "finding", "measurement",
                             inputs=[dep.measurement(EVENT, count)], **FIELDS)
        before = measurement.detail(self.db, EVENT, count)
        self.assertEqual(before["payload"]["reports"]["fixed"]["counts"]["present"], 1)
        for key, ms, options in [("prior", 80, {}), ("later", 150, {}),
                                 ("elsewhere", 110, dict(capture="other")),
                                 ("other", 110, dict(subject="other"))]:
            f.sample(key, ms, edit="cut", **options)
        self.assertTrue(observations.detail(self.db, EVENT, judged)["current"])
        self.assertTrue(measurement.detail(self.db, EVENT, count)["current"])

        f.sample("cut", 110, edit="cut")
        changed = visual.status(self.db, state["run_id"])
        self.assertEqual(changed["completed"], state["completed"])
        self.assertFalse(changed["current_drafts"][GLOSS])
        self.assertTrue(changed["requires_reinspection"][GLOSS])
        self.assertTrue(changed["current_drafts"]["beauty_lip_fill"])
        self.assertFalse(changed["requires_reinspection"]["beauty_lip_fill"])
        self.assertFalse(observations.current(self.db, EVENT, feature_id=GLOSS))
        self.assertFalse(observations.current(self.db, EVENT, feature_id=GLOSS, stage="adjudication"))
        stale = {r["revision_id"] for r in observations.stale(self.db, EVENT)}
        self.assertTrue({drafts[GLOSS], review, judged, raw["revision"], finding["revision"]} <= stale)
        self.assertTrue(all(not item["current"] for item in observations.history(
            self.db, EVENT) if item["revision_id"] in stale))
        self.assertFalse(observations.detail(self.db, EVENT, raw["revision"])["current"])
        self.assertFalse(observations.detail(self.db, EVENT, finding["revision"])["current"])
        self.assertTrue(any(q.get("feature_id") == GLOSS and q["status"] == "stale"
                            for q in inspection.review_queue(self.db, EVENT)))
        after = measurement.detail(self.db, EVENT, count)
        self.assertFalse(after["current"])
        self.assertEqual(before["payload"], after["payload"])
        result = measurement.calculate(self.db, EVENT, roster)["reports"]["fixed"]["counts"]
        self.assertEqual((result["present"], result["absent"], result["unresolved"]), (0, 0, 1))
        with self.assertRaisesRegex(ValueError, "stale"):
            dep.derive(self.db, EVENT, "finding", "reuse",
                       inputs=[dep.observation(EVENT, judged)], **FIELDS)
        f.sample("new", 130)
        with self.assertRaisesRegex(ValueError, "Stale"):
            f.draft(GLOSS, [link("last"), link("new")], stage="assisted", author="other",
                    origin="human", inputs=[drafts[GLOSS]])
        fresh = f.draft(GLOSS, [link("last"), link("new")], previous=drafts[GLOSS])
        self.assertTrue(observations.detail(self.db, EVENT, fresh)["current"])
        self.assertFalse(observations.detail(self.db, EVENT, judged)["current"])

    def test_enough_support_remains_in_an_uninterrupted_segment(self):
        f = self.case
        for i, ms in enumerate((100, 120, 140)):
            f.sample(str(i), ms)
        reading = f.draft(GLOSS, [link(str(i)) for i in range(3)])
        f.sample("cut", 110, edit="cut")
        self.assertTrue(observations.detail(self.db, EVENT, reading)["current"])
        f.sample("replay", 130, role="replay")
        self.assertFalse(observations.detail(self.db, EVENT, reading)["current"])

    def test_clip_conflicted_by_new_cut_and_fresh_attempt(self):
        f = self.case
        f.sample("clip", 200, end=300)
        revision = f.draft(GLOSS, [link("clip")])
        f.sample("cut", 250, edit="cut")
        self.assertFalse(observations.detail(self.db, EVENT, revision)["current"])
        with self.assertRaisesRegex(ValueError, "aligned frames"):
            f.draft(GLOSS, [link("clip")], previous=revision)

    def test_legacy_gloss_on_one_still_is_retained_only_as_history(self):
        # Simulate the formerly permissive write path without editing any record.
        with patch("runway_core.visual.evidence.check_support"):
            revision = self.case.draft(GLOSS, [link()])
        row = observations.detail(self.db, EVENT, revision)
        self.assertEqual(row["status"], "present")
        self.assertFalse(row["current"])
        self.assertEqual(row["invalid"], [dict(cause_id=revision, cause="temporal_support")])
        self.assertFalse(observations.current(self.db, EVENT, feature_id=GLOSS))
