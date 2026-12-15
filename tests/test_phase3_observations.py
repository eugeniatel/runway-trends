"""Phase 3 acceptance examples. All names, references, observations and results are synthetic."""

import sqlite3
import unittest

from runway_core import evidence, observations as obs, runs
from runway_core.db import migrate


def fixture(db, event="E"):
    packet = evidence.synthetic_case(event)
    packet["sources"].append(dict(source_id="notes", locator="urn:fixture", medium="document"))
    packet["states"] = [dict(appearance_id="a", state_id=s, description=s, ordinal=n)
                        for n, s in enumerate(("approach", "turn"), 1)]
    for view, subject in [("side", "one"), ("turn", "one"), ("second", "two")]:
        packet["slots"].append(dict(slot_id=view, source_id="gallery", kind="photo",
                                    locator="https://example.invalid/" + view,
                                    views=[dict(view_id=view, subject_id=subject, usable=True)]))
    packet["slots"].append(dict(slot_id="crop", parent_id="still", source_id="gallery",
                                kind="crop", locator="https://example.invalid/crop",
                                views=[dict(view_id="crop", subject_id="foreground", usable=True)]))
    evidence.intake(db, packet)
    for view in ("front", "side", "turn", "crop", "second"):
        look = "b" if view == "second" else "a"
        state = None if look == "b" else "turn" if view == "turn" else "approach"
        evidence.review(db, event, view, "matched", look, reviewer="fixture", state_id=state,
                        expected_revision=0, basis="Synthetic notched collar and fastening layout")
    for look, subject, garment in [("a", "A", "coat"), ("b", "B", "second-coat")]:
        obs.add_entity(db, event, look, subject, "subject", "wearer")
        obs.add_entity(db, event, look, garment, "physical_item", "coat", subject_id=subject)


def link(view="front", clue="Notched outline", visibility="clear", **kwargs):
    return dict(view_id=view, match_revision=1, clue=clue, visibility=visibility, **kwargs)


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        self.rules = obs.install_rules(self.db)
        fixture(self.db)

    def tearDown(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def add(self, key, kind, **kwargs):
        return obs.add_entity(self.db, "E", "a", key, kind, key, subject_id="A", **kwargs)

    def read(self, key="coat", feature="form_presence", status="present", **kwargs):
        args = dict(author="fixture", origin="software", method="case-v1", reason="Synthetic check",
                    region="whole", rule_revision=self.rules[feature], evidence=[link()])
        args.update(kwargs)
        return obs.record(self.db, "E", key, feature, status, **args)

    def detail(self, revision):
        return obs.detail(self.db, "E", revision)

    def derive(self, kind, key, inputs, **kwargs):
        payload = dict(
            measurement=dict(value=1, unit="appearance", denominator="one eligible appearance",
                             calculation="count once", uncertainty="conditional on match"),
            finding=dict(statement="One occurrence", limitations="one test case", uncertainty="unverified"),
            transformation=dict(reference="approach", retained="notched edge", change="fold opens",
                                effect="collar exposed", alternative="angle alone"))[kind]
        return obs.derive(self.db, "E", kind, key, scope="test", payload=payload, inputs=inputs,
                          author="tester", origin="software", method="fixture-v1", reason="fixture", **kwargs)

    def test_visible_form_and_component_with_unresolved_independence(self):
        self.add("skirt", "visible_form")
        self.add("tab", "component")
        skirt = self.read("skirt", value="skirt-like", alternatives=["integrated panel"],
                          missing="waist join concealed")
        self.read("tab", value="loop", evidence=[link(clue="Free edge at hip")])
        obs.add_relationship(self.db, "E", "join", "attachment", ["tab", "skirt"])
        join = self.read("join", "attachment", "indeterminate", alternatives=["loose overlap"],
                         missing="reverse view", evidence=[link(clue="Possible join under fold")])
        self.assertIsNone(self.detail(skirt)["parent_id"])
        self.assertEqual(self.detail(join)["status"], "indeterminate")
        self.assertEqual({p["kind"] for p in self.detail(join)["participants"]},
                         {"visible_form", "component"})
        self.assertEqual(self.db.execute("""SELECT count(*) FROM obs_entities
            WHERE appearance_id='a' AND kind='physical_item'""").fetchone()[0], 1)
        with self.assertRaises(ValueError):
            obs.add_relationship(self.db, "E", "inverse", "attachment", ["skirt", "tab"])

    def test_local_layers_two_states_same_garment_and_transform(self):
        for layer in ("shell", "lining"):
            self.add(layer, "layer", parent_id="coat")
        obs.add_relationship(self.db, "E", "order", "layering", ["shell", "lining"])
        before = self.read("order", "layering", region="collar", state_id="approach",
                           evidence=[link(clue="Shell returns over lining")])
        after = self.read("order", "layering", "absent", region="collar", state_id="turn",
                          negative_coverage="Entire turned edge shows lining outside shell",
                          evidence=[link("turn", "Lining wraps outside")])
        transform = self.derive("transformation", "fold", [after], references=[before])
        self.assertEqual(self.detail(transform)["inputs"], [after, before])
        diff = self.derive("measurement", "delta", [after, before])
        self.assertEqual(self.detail(diff)["inputs"], [after, before])
        self.assertEqual(self.detail(transform)["payload"]["reference"], "approach")
        self.assertEqual([r["state_id"] for r in obs.current(self.db, "E")], ["approach", "turn"])
        for state in ("turn", "foreign"):
            with self.assertRaises(ValueError):
                self.read("coat", state_id=state)
        with self.assertRaises(ValueError):
            self.read("order", "interaction")
        with self.assertRaises(ValueError):
            self.read("coat", "layering")

    def test_closed_split_toe_and_distinct_captures(self):
        self.add("shoe", "physical_item")
        self.read("shoe", "toe_division", region="toe", side="left",
                  evidence=[link(clue="Two bounded compartments")])
        revision = self.read("shoe", "toe_exposure", "absent", region="toe", side="left",
                             negative_coverage="All edges enclosed", evidence=[
                                 link(clue="Continuous toe cap"), link("crop", "Cap detail"),
                                 link("side", "Covered profile")])
        details = self.detail(revision)
        self.assertEqual(len(details["evidence"]), 3)
        self.assertEqual(len({e["capture_id"] for e in details["evidence"]}), 2)
        self.assertEqual([r["status"] for r in obs.current(self.db, "E")], ["present", "absent"])

    def test_bag_contact_and_beauty_overlap_remain_projected_only(self):
        self.add("bag", "physical_item")
        self.add("neckline", "component", parent_id="coat")
        self.add("hair", "region")
        self.add("thumbnail", "region")
        for key, src, dst in (("waist", "bag", "coat"), ("neck", "hair", "neckline")):
            obs.add_relationship(self.db, "E", key, "interaction", [src, dst])
            rev = self.read(key, "interaction", region=key, state_id="approach",
                            evidence=[link(clue=f"{src} interrupts {dst} contour")])
            self.assertEqual([p["entity_id"] for p in self.detail(rev)["participants"]], [src, dst])
        self.read("bag", "bag_support", "not_observable", evidence=[], region="shoulder",
                  missing="Strap path out of frame")
        self.read("thumbnail", "regional_beauty", side="right", region="right thumbnail",
                  evidence=[link(clue="Bright red center within nail edge")])
        self.assertFalse(obs.current(self.db, "E", feature_id="attachment"))
        self.assertEqual(len(obs.current(self.db, "E", feature_id="interaction")), 2)

    def test_design_in_two_appearances_without_item_merger(self):
        obs.add_family(self.db, "E", "family", scope="coat", principle="curved front and notch")
        obs.add_family(self.db, "E", "base", scope="coat", principle="matched edge and closures",
                       parent_id="family", level="base_design")
        for item, view in (("coat", "front"), ("second-coat", "second")):
            self.read(item, "family_membership", family_id="base",
                      evidence=[link(view, "Curved front and aligned closures")])
        rows = obs.current(self.db, "E", family_id="base")
        self.assertEqual({r["appearance_id"] for r in rows}, {"a", "b"})
        self.assertEqual({r["entity_id"] for r in rows}, {"coat", "second-coat"})
        self.assertEqual(self.detail(rows[0]["revision_id"])["family"]["level"], "base_design")

    def test_d38_and_negative_coverage(self):
        conflict = [link(), link("side", "Uninterrupted straight line", role="challenge")]
        statuses = dict(present={}, absent=dict(negative_coverage="Examined entire boundary"),
                        indeterminate=dict(alternatives=["fold"], missing="reverse"),
                        not_observable=dict(evidence=[], missing="outside frame"),
                        not_examined=dict(evidence=[]), not_applicable=dict(evidence=[]),
                        conflicting=dict(evidence=conflict))
        for status, options in statuses.items():
            self.read(status=status, qualifier=status, **options)
        self.assertEqual({r["status"] for r in obs.current(self.db, "E")}, set(obs.STATUSES))
        for status, opts in [
            ("absent", {}), ("absent", dict(negative_coverage="all", evidence=[])),
            ("present", dict(negative_coverage="checked")), ("not_examined", {}),
            ("not_observable", dict(evidence=[])), ("indeterminate", dict(alternatives=["A"])),
            ("present", dict(evidence=[link(visibility="occluded", limitation="hidden")])),
            ("absent", dict(negative_coverage="all", side="both", evidence=[link(side="left")])),
            ("absent", dict(negative_coverage="all", side="both", evidence=[link()])),
            ("absent", dict(negative_coverage="all", evidence=[link(visibility="partial", limitation="hem")])),
            ("conflicting", dict(evidence=[link(), link("crop", "same capture", role="challenge")])),
            ("conflicting", dict(evidence=[link(), link("turn", "different state", role="challenge")])),
            ("conflicting", dict(evidence=[link(), link("side", "unseen", "occluded",
                                                       role="challenge", limitation="hidden")])),
            ("present", dict(evidence=[link(visibility="invalid", limitation="unknown")])),
            ("missing", dict(evidence=[])),
        ]:
            with self.subTest(status=status, opts=opts), self.assertRaises(ValueError):
                self.read(status=status, **opts)
        self.assertEqual(len(obs.current(self.db, "E")), 7)
        self.read(status="absent", side="both", negative_coverage="both full surfaces",
                  evidence=[link(side="left"), link("side", side="right")])

    def test_claim_scope_component_only_separate_visual_basis_and_revised_document(self):
        self.add("cuff", "component", parent_id="coat")
        self.add("collar", "component", parent_id="coat")
        def claim(key, scope, look=None, target=None, **kwargs):
            return obs.add_claim(self.db, "E", key, source_id="notes", locator="folio 1",
                                 statement="Synthetic report", scope=scope, appearance_id=look,
                                 entity_id=target, author="writer", reason="Source check", **kwargs)
        def material(citation, target="cuff", **kwargs):
            return self.read(target, "component_material", qualifier="silk", basis="claim",
                             claims=[citation], evidence=[], **kwargs)
        show = claim("show", "collection")
        look = claim("look", "appearance", "a")
        cuff = claim("cuff", "entity", "a", "cuff")
        for source, target in ((show, "cuff"), (look, "cuff"), (cuff, "collar"), (cuff, "coat")):
            with self.assertRaises(ValueError):
                material(source, target)
        with self.assertRaises(ValueError):
            self.read("cuff", "component_material", qualifier="silk")
        with self.assertRaises(ValueError):
            self.read("cuff", claims=[cuff])
        reported = material(cuff)
        self.read("cuff", basis="claim", claims=[cuff], evidence=[])
        self.read("cuff", status="not_observable", missing="covered", evidence=[])
        self.assertEqual([r["status"] for r in obs.current(self.db, "E")], ["not_observable"])
        self.assertEqual(len(obs.current(self.db, "E", basis="claim")), 2)
        new = claim("cuff", "entity", "a", "collar", previous=cuff)
        self.assertFalse(self.detail(reported)["current"])
        self.assertEqual(self.detail(cuff)["entity_id"], "cuff")
        self.assertEqual(self.detail(new)["entity_id"], "collar")
        self.assertFalse(obs.current(self.db, "E", basis="claim"))
        with self.assertRaises(ValueError):
            material(cuff, previous=reported)
        edge = claim("edge", "entity", "a", "cuff", side="left", region="edge", state_id="approach")
        exact = dict(side="left", region="edge", state_id="approach")
        for wrong in (dict(side="right"), dict(region="whole"), dict(state_id="turn")):
            with self.assertRaises(ValueError):
                material(edge, **dict(exact, **wrong))
        material(edge, **exact)

    def test_event_isolation_even_when_ids_repeat(self):
        fixture(self.db, "F")
        obs.add_entity(self.db, "F", "a", "other", "component", "tab", subject_id="A")
        other = obs.record(self.db, "F", "coat", "form_presence", "present",
                           rule_revision=self.rules["form_presence"], author="x", reason="test",
                           method="test", region="whole", evidence=[link()])
        for ids in (["coat", "other"], ["coat", "second-coat"], ["coat", "coat"], ["coat"]):
            with self.assertRaises(ValueError):
                obs.add_relationship(self.db, "E", "pair", "interaction", ids)
        with self.assertRaises(ValueError):
            self.add("tab", "component", parent_id="second-coat")
        with self.assertRaises(ValueError):
            self.read(evidence=[link("second")])
        with self.assertRaises(ValueError):
            self.derive("measurement", "m", [other])
        with self.assertRaises(ValueError):
            self.read(previous=other)
        with self.assertRaises(ValueError):
            self.detail(other)
        own = self.read()
        evidence.review(self.db, "F", "front", "disputed", "a", reviewer="test",
                        basis="rediscuss", expected_revision=1)
        self.assertFalse(obs.current(self.db, "F"))
        self.assertTrue(self.detail(own)["current"])

    def test_changed_reading_rule_and_match_invalidate_transitive_dependencies(self):
        source = self.read()
        measure = self.derive("measurement", "m", [source])
        finding = self.derive("finding", "f", [measure])
        for cause in ("reading", "rule", "match"):
            with self.subTest(cause=cause):
                old = source
                if cause == "reading":
                    source = self.read(previous=source)
                elif cause == "rule":
                    prior = obs.rule(self.db, "form_presence")
                    definition = prior["definition"]
                    definition["validation"] = "Synthetic revised recording instruction"
                    version = obs.define_rule(self.db, "form_presence", definition, author="test",
                                              reason="Test only", previous=prior["rule_revision"])
                    self.assertEqual(obs.install_rules(self.db)["form_presence"], version)
                    with self.assertRaises(ValueError):
                        self.read(previous=source)
                    self.rules["form_presence"] = version
                    source = self.read(previous=source)
                else:
                    evidence.review(self.db, "E", "front", "disputed", "a", reviewer="test",
                                    basis="rediscuss", expected_revision=1)
                    source = self.read(previous=source, evidence=[link("side")])
                self.assertEqual({r["revision_id"] for r in obs.stale(self.db, "E")}, {measure, finding})
                self.assertFalse(self.detail(finding)["current"])
                self.assertEqual([r["revision_id"] for r in obs.trace(self.db, "E", finding)],
                                 [old, measure, finding])
                with self.assertRaises(ValueError):
                    self.derive("finding", "f", [measure], previous=finding)
                measure = self.derive("measurement", "m", [source], previous=measure)
                finding = self.derive("finding", "f", [measure], previous=finding)
                self.assertTrue(self.detail(finding)["current"])
        self.assertEqual(obs.stale(self.db, "E"), [])
        edits = obs.history(self.db, "E", kind="finding", object_id="f")
        self.assertEqual([r["current"] for r in edits], [0, 0, 0, 1])
        self.assertEqual(edits[-1]["revision_id"], finding)
        self.assertEqual(edits[0]["superseded_by"], edits[1]["revision_id"])
        self.assertNotIn("Synthetic revised", self.detail(1)["rule"]["definition"]["validation"])
        with self.assertRaises(ValueError):
            self.derive("measurement", "m", [finding], previous=measure)

    def test_registry_coverage_does_not_claim_validation(self):
        report = obs.coverage(self.db)
        self.assertEqual(report["registered"], 222)
        self.assertEqual(len(report["features"]), 10)
        self.assertLess(len(report["referenced"]), report["registered"])
        self.assertIn("D20", report["referenced"])
        for bad in (["D223"], ["D1"], [], ["D38", "D38"]):
            with self.assertRaises(ValueError):
                obs.define_rule(self.db, "additional", dict(obs.rule(self.db, "toe_exposure")["definition"],
                                 decisions=bad), author="test", reason="bad reference")
        with self.assertRaises(ValueError):
            obs.define_rule(self.db, "toe_exposure", obs.rule(self.db, "toe_exposure")["definition"],
                            previous=self.rules["form_presence"], author="test", reason="wrong token")

    def test_bad_link_and_outer_transaction_remain_atomic(self):
        self.db.execute("BEGIN")
        first = self.read()
        with self.assertRaises(ValueError):
            self.read(previous=first, evidence=[link(), link("side", visibility="bad", limitation="test")])
        self.assertTrue(self.db.in_transaction)
        self.assertTrue(self.detail(first)["current"])
        other = self.read(qualifier="other")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO obs_dependencies VALUES ('E',?,?,'support',0)", (other, first))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("""INSERT INTO obs_evidence
                SELECT event_id,revision_id,view_id,match_revision,capture_id,'extra',visibility,
                       role,side,limitation,token FROM obs_evidence WHERE revision_id=?""", (first,))
        for sql in ("DELETE FROM obs_evidence", "UPDATE obs_revisions SET reason='changed'",
                    "INSERT OR REPLACE INTO obs_revisions SELECT * FROM obs_revisions",
                    "INSERT OR REPLACE INTO obs_evidence SELECT * FROM obs_evidence",
                    "INSERT OR REPLACE INTO obs_readings SELECT * FROM obs_readings",
                    "DELETE FROM obs_rules", "UPDATE obs_entities SET label='changed'"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)
        self.db.rollback()
        self.assertFalse(obs.current(self.db, "E"))

    def test_run_retry_reuses_exact_observation_token(self):
        run = runs.start(self.db, dict(collection="E", scope="fixture", input_version="fixture-v1",
                                     software_version="test", method_version="Edition 5",
                                     sources={"gallery": "1"}, models={}, settings={}, steps=["read"]))
        def record(work):
            return obs.record(work, "E", "coat", "form_presence", "present", author="fixture",
                              run_id=run, method="test-v1", reason="test", region="whole",
                              evidence=[link()], rule_revision=self.rules["form_presence"])
        runs.perform(self.db, run, "read", record)
        runs.perform(self.db, run, "read", record)
        row, = obs.current(self.db, "E")
        self.assertEqual(row["run_id"], run)
