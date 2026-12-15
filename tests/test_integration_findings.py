"""Operator-only D178 freezes from a synthetic Phase 6 collection."""

from copy import deepcopy

from runway_core import evidence, runs, synthesis
from runway_core.collection.workflow import analyze
from runway_core.evaluation.findings import freeze_findings, recheck_findings
from . import test_integration_collection as fixture
from .test_phase5a_measurement import META
from .test_phase6e_families import FamilyFixture


class FindingsFreeze(FamilyFixture):
    def setUp(self):
        super().setUp()
        self.plan = fixture.CollectionAnalysis.plan(self)
        self.plan["synthesis"]["history"] = [dict(selection="exploratory", result="empty")]
        scope = dict(unit="appearance", definition="visible opening/v1", levels=["boundaries"],
                     order=list("abcde"), boundary_tolerance=0)
        comparison = dict(event_id="E", roster=list("abcde"), method="synthetic/v1",
                          matching="exact_ids", scopes={"open": scope})
        self.protocol = dict(reference_scope="Full synthetic walk", matching_rule="Same cases and scope",
                             cutoffs=[1, 3], comparison=comparison)

    def rights(self, decision="allowed", previous=0, source="studio"):
        evidence.set_permission(self.c, "E", source, "evaluation", decision, reviewer="fixture",
                                basis="Synthetic permission", expected_revision=previous)

    def freeze(self, draft):
        return freeze_findings(self.c, draft, self.protocol, **META)

    def test_detached_draft_search_rankings_and_protocol_history(self):
        self.rights()
        draft = analyze(self.c, self.plan)
        original = deepcopy(draft)
        plan = deepcopy(self.protocol)
        key = self.freeze(draft)
        self.assertEqual(self.freeze(draft), key)
        draft["priorities"]["synthesis"].clear()
        self.protocol["comparison"]["scopes"]["open"]["boundary_tolerance"] = 1
        other = self.freeze(original)
        self.assertNotEqual(key, other)
        before = self.c.total_changes
        saved = recheck_findings(self.c, key)
        self.assertEqual(self.c.total_changes, before)
        self.assertEqual((saved["event_id"], saved["status"]), ("E", "rehearsal"))
        self.assertEqual((saved["draft"], saved["protocol"]), (original, plan))
        self.assertEqual(saved["draft"]["validation"]["independent"], "not_evaluated")
        self.assertEqual(saved["draft"]["results"][-1]["selection"], "exploratory")
        self.assertEqual(recheck_findings(self.c, other)["protocol"], self.protocol)
        self.assertEqual(len(runs.status(self.c, key)["history"]), 1)

    def test_current_rights_for_order_and_measurement_sources(self):
        self.intake(sources=[dict(source_id=key, medium="document", locator="urn:" + key)
                             for key in ("order", "unused")])
        evidence.record_order(self.c, "E", "ac", before_view="v-a", after_view="v-c",
            source_id="order", locator="urn:order", kind="reconciled", reviewer="fixture", basis="Synthetic")
        draft = analyze(self.c, self.plan)
        with self.assertRaises(PermissionError):
            self.freeze(draft)
        self.rights()
        with self.assertRaisesRegex(PermissionError, "order"):
            self.freeze(draft)
        self.rights(source="order")
        key = self.freeze(draft)
        self.assertEqual(set(runs.status(self.c, key)["manifest"]["sources"]), {"studio", "order"})
        self.rights("denied", 1)
        with self.assertRaises(PermissionError):
            recheck_findings(self.c, key)
        self.rights("allowed", 2)
        with self.assertRaisesRegex(ValueError, "Stale"):
            recheck_findings(self.c, key)
        self.assertNotEqual(key, self.freeze(draft))

    def test_new_appearance_blocks_reuse_without_erasing_history(self):
        self.rights()
        draft = analyze(self.c, self.plan)
        key = self.freeze(draft)
        self.register("f")
        with self.assertRaisesRegex(ValueError, "Stale"):
            recheck_findings(self.c, key)
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.freeze(draft)
        self.assertEqual(runs.status(self.c, key)["completed"]["freeze_findings"], draft)

    def test_freeze_retains_permissions_behind_a_derived_view(self):
        self.rights()
        self.intake(sources=[dict(source_id="crop-source", medium="photo", locator="urn:crop")],
                    slots=[dict(slot_id="crop", source_id="crop-source", kind="crop",
                                parent_id="slot-a", capture_id="c-a", locator="urn:crop:slot",
                                views=[dict(view_id="crop", subject_id="test", usable=True)])])
        self.rights(source="crop-source")
        draft = analyze(self.c, self.plan)
        with self.assertRaisesRegex(PermissionError, "derivatives"):
            self.freeze(draft)
        def allow(decision, prior):
            evidence.set_permission(self.c, "E", "studio", "derivatives", decision,
                expected_revision=prior, reviewer="fixture", basis="Synthetic permission")
        allow("allowed", 0)
        key = self.freeze(draft)
        allow("denied", 1)
        allow("allowed", 2)
        with self.assertRaisesRegex(ValueError, "Stale"):
            recheck_findings(self.c, key)

    def test_reject_forged_priorities_and_exactly_replayed_unsupported_claim(self):
        self.rights()
        draft = analyze(self.c, self.plan)
        draft["priorities"]["synthesis"].reverse()
        with self.assertRaisesRegex(ValueError, "altered"):
            self.freeze(draft)
        source = draft["request"]["results"][0]["id"]
        request = dict(draft["request"], challenges={source: dict(claim_type="trend")})
        unsupported = synthesis.verify(self.c, draft["context"], request)
        self.assertEqual(unsupported["results"][0]["replay"]["status"], "matched")
        self.assertEqual(unsupported["results"][0]["status"], "provisional")
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            self.freeze(unsupported)
        self.assertEqual(self.c.execute("SELECT count(*) FROM analysis_runs").fetchone()[0], 0)

    def test_explicit_protocol_and_completed_matching_run_required(self):
        self.rights()
        draft = analyze(self.c, self.plan)
        for bad in (dict(reference_scope=" "), dict(matching_rule=None), dict(comparison=[]),
                    dict(comparison=dict(event_id="F")), dict(comparison=dict(roster=["a", "b"])),
                    dict(cutoffs=[True]), dict(cutoffs=[0]), dict(cutoffs=[1, 1]), dict(cutoffs=[7]),
                    dict(cutoffs=[]), dict(independent=True)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                freeze_findings(self.c, draft, dict(self.protocol, **bad), **META)
        key = self.freeze(draft)
        manifest = runs.status(self.c, key)["manifest"]
        fake = runs.start(self.c, dict(manifest, input_version="wrong"))
        with self.assertRaises(ValueError):
            recheck_findings(self.c, fake)
        runs.checkpoint(self.c, fake, "freeze_findings", draft)
        with self.assertRaises(ValueError):
            recheck_findings(self.c, fake)
