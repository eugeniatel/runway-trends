"""Synthetic D178 rehearsal through actual measurement, synthesis, lock and comparison."""

from runway_core import evidence
from runway_core.collection.workflow import analyze
from runway_core.evaluation.findings import freeze_findings
from runway_core.evaluation.reconstruction import appearance_protocol, compare_findings
from . import test_integration_collection as fixture
from .test_phase5a_measurement import META
from .test_phase6e_families import FamilyFixture


class Reconstruction(FamilyFixture):
    def setUp(self):
        super().setUp()
        self.plan = fixture.CollectionAnalysis.plan(self)
        evidence.set_permission(self.c, "E", "studio", "evaluation", "allowed", reviewer="fixture",
                                basis="Synthetic permission", expected_revision=0)

    def lock(self, draft, plan):
        protocol = dict(reference_scope="All five synthetic looks", matching_rule="Same appearance IDs",
                        cutoffs=[1], comparison=plan)
        return freeze_findings(self.c, draft, protocol, **META)

    def external(self, plan):
        # Same total as the draft, but c and e have exchanged states.
        spec = plan["scopes"]["open"]
        states = dict(a="present", b="present", c="absent", d="absent", e="present")
        scope = dict(unit="appearance", definition=spec["definition"], trace=dict(source="reference/v1"),
                     complete=spec["levels"], observations=states, counts=dict(present=3, eligible=5, unresolved=0))
        if "order" in spec:
            scope.update(order=spec["order"], positions=[states[k] for k in spec["order"]])
        return dict(event_id="E", method=plan["method"], roster=list("abcde"), scopes={"open": scope})

    def test_equal_totals_hide_two_wrong_looks_and_a_changed_closing_run(self):
        draft = analyze(self.c, self.plan)
        plan = appearance_protocol(draft, ["open"], sequence=True)
        run = self.lock(draft, plan)
        before = self.c.total_changes
        out = compare_findings(self.c, run, self.external(plan))
        self.assertEqual(before, self.c.total_changes)
        self.assertEqual((out["status"], out["independence"]), ("rehearsal", "unverified"))
        trace = out["trace"]["frozen"]["scopes"]["open"]["trace"]
        self.assertEqual((trace["source"], trace["measurement"]), (run, self.pins["open"]))
        self.assertEqual(len(trace["members"]["a"]["revisions"]), 2)
        views = [v for slot in trace["members"]["a"]["slots"] for v in trace["views"][slot]]
        self.assertEqual({(v["source_id"], v["view_id"], v["match_revision"]) for v in views},
                         {("studio", "v-a", 1), ("studio", "second", 1)})
        self.assertEqual(len(trace["sequence"]["pins"]), 4)
        pair = out["comparisons"]["frozen_vs_adjudicated"]["open"]
        self.assertEqual(pair["counts"]["result"]["percentage_points"], 0)
        outcomes = pair["observations"]["result"]["outcomes"]
        self.assertEqual((outcomes["false_positive"], outcomes["false_absence"]), (["c"], ["e"]))
        positions = pair["positions"]["result"]
        self.assertEqual((positions["missed"], positions["extra"]), ([5], [3]))
        self.assertTrue(positions["closing_run_lost"])
        self.assertIsNone(out["comparisons"]["frozen_vs_independent"]["open"]["counts"]["result"])
        self.register("f")
        with self.assertRaisesRegex(ValueError, "Stale"):
            compare_findings(self.c, run, self.external(plan))

    def test_hypothetical_walk_never_supplies_positions_or_changes_frozen_scope(self):
        job = next(job for job in self.plan["analyses"] if job["module"] == "sequence")
        job["request"]["scenarios"] = [dict(kind="hypothetical", name="possible",
                                             positions=list("abcde"), basis="Synthetic reconstruction")]
        draft = analyze(self.c, self.plan)
        with self.assertRaisesRegex(ValueError, "reconciled"):
            appearance_protocol(draft, ["open"], sequence=True)
        for keys in ([], ["open", "open"], ["family"], ["missing"]):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                appearance_protocol(draft, keys)
        plan = appearance_protocol(draft, ["open"])
        run = self.lock(draft, plan)
        external = self.external(plan)
        worksheet = self.external(plan)
        worksheet.update(method="manual/v1")
        worksheet["scopes"]["open"]["trace"]["source"] = "worksheet/v1"
        result = compare_findings(self.c, run, external, worksheet)
        self.assertNotIn("positions", result["comparisons"]["frozen_vs_independent"]["open"])
        self.assertEqual(result["independence"], "unverified")
        with self.assertRaisesRegex(ValueError, "method"):
            compare_findings(self.c, run, worksheet)
        plan["scopes"]["open"]["levels"] = ["counts"]
        with self.assertRaisesRegex(ValueError, "protocol"):
            compare_findings(self.c, self.lock(draft, plan), external)

    def test_full_appearance_roster_does_not_restore_withheld_prevalence(self):
        self.stage("shoulder", "garments_shoulder_coverage", dict.fromkeys("abcde", "full"),
                   region="shoulder", unit="appearance")
        draft = analyze(self.c, dict(event_id="E", measurements={"shoulder": self.pins["shoulder"]},
                        analyses=[dict(module="composition", request=dict(question="shoulder"))]))
        self.assertTrue(draft["profiles"]["shoulder"]["withheld_reason"])
        with self.assertRaisesRegex(ValueError, "prevalence"):
            appearance_protocol(draft, ["shoulder"])
