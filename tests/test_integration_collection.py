"""One synthetic show through all seven Phase 6 packages. No real reviewer data."""

from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from runway_core import dependencies as dep, evidence, measurement, synthesis
from runway_core.collection.workflow import analyze
from .test_phase5a_measurement import META
from .test_phase6e_families import FamilyFixture


class CollectionAnalysis(FamilyFixture):
    def plan(self):
        self.register("de")
        ids = "abcde"
        evidence.intake(self.c, dict(event=dict(event_id="E", sequence_gaps=0,
            gap_basis="Synthetic complete walk"), slots=[dict(slot_id="detail", source_id="studio",
            capture_id="second", kind="photo", locator="urn:fixture:detail",
            views=[dict(view_id="second", subject_id="test", usable=True)])]))
        evidence.review(self.c, "E", "second", "matched", "a", reviewer="align",
                        basis="Second synthetic angle", expected_revision=0)
        for a, b in zip(ids, ids[1:]):
            evidence.record_order(self.c, "E", a + b, before_view="v-" + a, after_view="v-" + b,
                source_id="studio", locator="urn:synthetic", kind="reconciled", status="supported",
                basis="Synthetic order", reviewer="fixture", expected_revision=0)
        self.stage("family", "family_membership", dict(zip(ids, "++---")), level="base_design")
        for name, feature, pattern in (("open", "toe_exposure", "11100"), ("split", "toe_division", "10101")):
            for look, bit in zip(ids, pattern):
                for side in ("left", "right"):
                    # Two different views of a single opening remain one appearance.
                    views = ["v-a", "second"] if look == "a" else ["v-" + look]
                    links = [dict(view_id=view, match_revision=1, side=side,
                                  visibility="clear", clue="Synthetic toe boundary") for view in views]
                    args = dict(feature_id=feature, side=side, region="toe", evidence=links)
                    status = "present" if bit == "1" else "absent"
                    review = self.read(look, status, stage="assisted", unproposed=True, **args)
                    self.read(look, status, stage="adjudication", inputs=[review], **args)
            roster = self.roster(self.sides(*ids), name=name, feature_id=feature, unit="appearance")
            revision = measurement.measure(self.c, "E", name, roster_revision=roster, **META)
            self.pins[name] = dep.measurement("E", revision)
        keys = ["open", "split"]
        return dict(event_id="E", measurements=self.pins, analyses=[
            dict(module="composition", request=dict(question="open")),
            dict(module="composition", request=dict(question="split")),
            dict(module="cooccurrence", request=dict(left="open", right="split", unit="appearance")),
            dict(module="sequence", request=dict(questions=keys, scenarios=[dict(name="walk", kind="reconciled")])),
            dict(module="families", request=dict(kind="families", memberships=["family"],
                                                groupings={"proposed": {"family": []}})),
            dict(module="discovery", request=dict(questions=keys, mode="screened", resolution="Per look",
                                                 allocation="equal_look", search=dict(widths=[2])))],
            synthesis=dict(dominance=keys))

    def test_one_plan_all_sections_and_read_only_cli(self):
        plan = self.plan()
        original, changes = deepcopy(plan), self.c.total_changes
        packet = analyze(self.c, plan)
        self.assertEqual((plan, self.c.total_changes), (original, changes))
        self.assertEqual(packet["validation"]["independent"], "not_evaluated")
        self.assertEqual(len(packet["results"]), 6)
        for f in packet["results"]:
            self.assertEqual(f["replay"]["status"], "matched", f["replay"])
            self.assertEqual(f["status"], "bounded_draft", f.get("challenge"))
        self.assertEqual(packet["results"][-1]["selection"], "exploratory")
        sections = packet["sections"]
        self.assertEqual(len(sections), 7)
        self.assertTrue(all(sections.values()))
        for p in sections["composition"]:
            if "counts" in p:
                self.assertEqual((p["counts"]["present"], p["counts"]["eligible"]), (3, 5))
        self.assertEqual(sections["dominant_characteristics"][-1]["status"], "tie")
        self.assertEqual(sections["relationships"][0]["measure"]["joint"]["present"], 2)
        features = sections["internal_structure"][0]["measure"]["examined"]["walk"]["features"]
        self.assertEqual(features["open"]["run_lengths"], [3])
        self.assertEqual(features["split"]["run_lengths"], [1, 1, 1])
        group = sections["variation_and_transformation"][0]["groupings"]["proposed"]
        self.assertEqual(group["supported_design_count"], 1)
        cells = packet["context"]["questions"]["open"]["payload"]["inputs"]
        self.assertEqual({e["view_id"] for c in cells if c["appearance_id"] == "a"
                          for e in c["evidence"]}, {"v-a", "second"})
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "review.sqlite"
            conn = sqlite3.connect(path)
            try:
                self.c.backup(conn)
            finally:
                conn.close()
            before = path.read_bytes()
            result = subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.collection",
                                     "--db", str(path), "analyze", "-"], text=True, capture_output=True,
                                    input=json.dumps(plan), timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), packet)
            self.assertEqual(path.read_bytes(), before)

    def test_new_appearance_withdraws_findings_but_retains_proposals(self):
        plan = self.plan()
        saved = analyze(self.c, plan)
        old = deepcopy(saved)
        self.intake(appearances=[dict(appearance_id="f", walk_id="walk-f", basis="Synthetic late arrival")])
        with self.assertRaisesRegex(ValueError, "Stale"):
            analyze(self.c, plan)
        after = synthesis.verify(self.c, saved["context"], saved["request"])
        change = synthesis.changes(saved, after, reason="The look roster expanded")
        self.assertCountEqual(change["withdrawn"], [r["source_id"] for r in saved["results"]])
        self.assertFalse(any(after["sections"].values()))
        self.assertEqual(saved, old)
        self.assertEqual(after["request"], saved["request"])

    def test_rejects_arbitrary_dispatch_and_injected_conclusions(self):
        plan = self.plan()
        for invalid in (dict(analyses=[]), dict(analyses=[dict(module="os", request={})]),
                        dict(orders="yes"), dict(synthesis=dict(results=[]))):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                analyze(self.c, dict(plan, **invalid))
