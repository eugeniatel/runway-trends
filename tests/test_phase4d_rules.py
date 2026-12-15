"""Phase 4D contract, scope and revision tests. Fabricated records in memory only."""

import copy
import json
import sqlite3
import unittest

from runway_core import evidence, observations as obs, surfaces as s
from runway_core.db import migrate
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.registry import _validate
from tests.test_phase3_observations import fixture, link


def material(**changes):
    cues = dict(component_id="cuff", source_component_id="cuff", item_matched=True,
                target="wool", reported="wool", dimension="fiber", scope="entity",
                assertion="states", statement="Cuff, wool blend")
    return {**cues, **changes}


class RuleTests(unittest.TestCase):
    def test_phase3_definitions_examples(self):
        self.assertIs(s.FEATURES["component_material"], DEFINITIONS["component_material"])
        references = set()
        for name, rule in s.FEATURES.items():
            self.assertTrue(name == "component_material" or name.startswith("surfaces_"))
            _validate(rule)
            references.update(rule["decisions"])
            self.assertNotIn(s.assess(name, {})["status"], ("present", "absent"))
        self.assertTrue({f"D{i}" for i in range(79, 133)} <= references)
        for ex in s.examples():
            before = copy.deepcopy(ex)
            answer = s.assess(ex["feature_id"], ex["cues"])
            self.assertEqual(answer["status"], ex["expected_status"])
            self.assertEqual(ex, before)
            self.assertEqual(s.assess(ex["feature_id"], ex["cues"]), json.loads(json.dumps(answer)))

    def test_all_joint_cues_required(self):
        for suffix, (_, _, cues, _) in s.TESTS.items():
            key = "surfaces_" + suffix
            values = dict.fromkeys(cues.split(), True)
            with self.subTest(key=key):
                self.assertEqual(s.assess(key, values)["status"], "present")
                for field in values:
                    other = {k: v for k, v in values.items() if k != field}
                    self.assertEqual(s.assess(key, other)["status"], "indeterminate")
                self.assertEqual(s.assess(key, dict(values, limitation="confounded"))["status"],
                                 "indeterminate")

    def test_malformed_cues(self):
        for cues in [[], {"shifts_with_geometry": 1}, {"conflict": True}, {"status": "present"},
                     {"sharp_highlight": "false"}, {"unavailable": " "},
                     {"unexamined": "no", "inspected_scope": "all"},
                     dict(sharp_highlight=True, shifts_with_geometry=True, contrary_evidence="fixed")]:
            with self.subTest(cues=cues), self.assertRaises(ValueError):
                s.assess("surfaces_gloss", cues)
        with self.assertRaises(ValueError):
            s.assess("gloss", {})
        with self.assertRaises(ValueError):
            s.assess("component_material", material(item_matched="yes"))

    def test_material_appearance_is_not_a_fiber_claim(self):
        for cues in [material(source_component_id="tie"), material(item_matched=False),
                     material(scope="appearance"), material(scope="collection"),
                     material(reported="brocade"), material(statement="Woolly appearance"),
                     material(assertion="mentions"), material(statement="A reflective surface"),
                     material(statement="Wool-like cuff"), material(statement="No wool used")]:
            with self.subTest(cues=cues):
                self.assertIn(s.assess("component_material", cues)["status"],
                              ("not_observable", "indeterminate"))
        self.assertEqual(s.assess("component_material", material())["value"], "wool")
        with self.assertRaises(ValueError):
            s.assess("component_material", dict(metal_like_reflection=True, contrast_structure=True))
        self.assertEqual(s.assess("surfaces_iridescence", dict(angle_change=True,
                         repeated_hue_shift=True, tracked_patch=True, stable_processing=True,
                         comparable_light=False))["status"], "indeterminate")

    def test_claim_dimensions_and_matched_test(self):
        cues = material(dimension="composition", specimen_id="spec-1", method="fixture spectrometry",
                        conditions="dry cuff specimen", result="wool detected", specimen_matched=True)
        answer = s.assess("surfaces_specimen", cues)
        self.assertIn("spec-1", answer["reason"])
        self.assertIn("Attributed", answer["uncertainty"])
        for field in ("specimen_id", "conditions", "method", "result", "specimen_matched"):
            incomplete = {k: v for k, v in cues.items() if k != field}
            self.assertEqual(s.assess("surfaces_specimen", incomplete)["status"], "not_observable")
        for key, dim, term in (("process", "operation", "embossing"), ("color_name", "color", "umber"),
                               ("intent", "intent", "recreate wear")):
            c = material(target=term, reported=term, dimension=dim, statement="Cuff, " + term)
            self.assertEqual(s.assess("surfaces_" + key, c)["value"], term)
        with self.assertRaises(ValueError):
            s.assess("surfaces_specimen", material())


class RecordingTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        fixture(self.db)
        evidence.set_permission(self.db, "E", "notes", "automated_analysis", "allowed",
                                reviewer="fixture", basis="Synthetic only", expected_revision=0)
        for key in ("cuff", "lining"):
            obs.add_entity(self.db, "E", "a", key, "component", key, subject_id="A", parent_id="coat")
        self.rules = obs.install_rules(self.db)
        for feature in ("surfaces_gloss", "surfaces_contrast"):
            self.rules[feature] = obs.define_rule(self.db, feature, s.FEATURES[feature],
                                                   author="fixture", reason="scoped check")

    def tearDown(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def claim(self, **changes):
        fields = dict(source_id="notes", locator="synthetic line 1", scope="entity",
                      appearance_id="a", entity_id="cuff", side="left", region="edge",
                      statement="Cuff, wool blend", author="source mapper", reason="fixture")
        return obs.add_claim(self.db, "E", "declaration", **{**fields, **changes})

    def propose(self, pin, cues=None, **changes):
        args = dict(claim_revision=pin, rule_revision=self.rules["component_material"],
                    region="edge", side="left", author="fixture")
        return s.record_attribution(self.db, "E", "cuff", "component_material",
                                    material() if cues is None else cues, **{**args, **changes})

    def test_claim_scope_and_revision(self):
        pin = self.claim()
        for change in [dict(side="right"), dict(region="outside"), dict(cues=material(statement="wool")),
                       dict(cues=material(source_component_id="lining"))]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.propose(pin, **change)
        proposed = self.propose(pin)
        reading, = obs.current(self.db, "E", basis="claim")
        self.assertEqual((reading["stage"], reading["qualifier"], reading["origin"]),
                         ("draft", "wool", "software"))
        self.assertFalse(obs.current(self.db, "E", stage="adjudication", basis="claim"))
        self.assertEqual(obs.detail(self.db, "E", proposed)["inputs"], [pin])
        new = self.claim(previous=pin, entity_id="lining")
        for p in [pin, new]:
            with self.assertRaises(ValueError):
                self.propose(p, previous=proposed)
        self.assertFalse(obs.detail(self.db, "E", proposed)["current"])

    def test_no_recording_with_revised_rule(self):
        pin = self.claim()
        rev = obs.define_rule(self.db, "component_material", s.FEATURES["component_material"],
                              author="fixture", reason="new revision", previous=self.rules["component_material"])
        for version in (rev, self.rules["component_material"]):
            with self.assertRaises(ValueError):
                self.propose(pin, rule_revision=version)

    def test_block_denied_source_before_processing(self):
        pin = self.claim()
        evidence.set_permission(self.db, "E", "notes", "automated_analysis", "denied",
                                reviewer="fixture", basis="Synthetic only", expected_revision=1)
        with self.assertRaises(PermissionError):
            self.propose(pin)
        self.assertFalse(obs.current(self.db, "E", basis="claim"))

    def test_explicit_exclusion_vs_caption_silence(self):
        words = "The cuff contains no wool"
        pin = self.claim(statement=words)
        rev = self.propose(pin, material(statement=words, assertion="excludes"))
        detail = obs.detail(self.db, "E", rev)
        self.assertEqual((detail["status"], detail["negative_coverage"]), ("absent", words))
        new = self.claim(previous=pin, statement="Blue cuff")
        rev = self.propose(new, material(statement="Blue cuff", assertion="mentions"), previous=rev)
        self.assertEqual(obs.detail(self.db, "E", rev)["status"], "indeterminate")

    def visual(self, cues, links, qualifier=""):
        return obs.record(self.db, "E", "cuff", "surfaces_gloss", region="edge", side="left",
                          author="fixture", method="test", origin="machine", state_id="approach",
                          evidence=links, qualifier=qualifier, rule_revision=self.rules["surfaces_gloss"],
                          **s.assess("surfaces_gloss", cues))

    def test_d38_and_phase3_support(self):
        clear = link(clue="Moving specular edge")
        cases = dict(present=(s.examples()[0]["cues"], [clear]),
                     absent=(dict(inspected_scope="Full edge under rotation",
                                  contrary_evidence="Consistent diffuse response"), [link(clue="Diffuse")]),
                     indeterminate=(s.examples()[1]["cues"], [link(clue="Bright edge")]),
                     not_observable=(dict(unavailable="covered"), []),
                     not_examined=(dict(unexamined="unfinished"), []),
                     not_applicable=(dict(inapplicable="No such surface"), []),
                     conflicting=(dict(conflict="Incompatible responses at equal orientation"),
                                  [clear, link("side", "Matte edge", role="challenge")]))
        for status, (cues, links) in cases.items():
            self.assertEqual(obs.detail(self.db, "E", self.visual(cues, links, status))["status"], status)
        with self.assertRaises(ValueError):
            self.visual(cases["conflicting"][0], [clear, link("crop", role="challenge")])
        with self.assertRaises(ValueError):
            self.visual(cases["present"][0], [link("turn")])
        self.assertNotEqual(s.assess("surfaces_gloss", dict(contrary_evidence="no glint"))["status"], "absent")

    def test_pinned_measurement_stales_with_match(self):
        pin = self.visual(s.examples()[0]["cues"], [link(clue="Moving localized glint")])
        measured = s.coverage([[1, 1, 1, 1]], [[[1, 1, 0, 0]]], possible=[[[0, 0, 0, 1]]])
        payload = dict(value=measured["lower"], unit="projected fraction", denominator="4 cuff pixels",
                       calculation="Union over visible edge", uncertainty="One mixed pixel", coverage=measured)
        result = obs.derive(self.db, "E", "measurement", "area", inputs=[pin], scope="left cuff",
                            author="fixture", method="draft arithmetic", reason="test", payload=payload)
        self.assertEqual(obs.trace(self.db, "E", result)[-1]["payload"]["coverage"]["upper"], .75)
        evidence.review(self.db, "E", "front", "disputed", "a", reviewer="fixture",
                        expected_revision=1, basis="synthetic challenge")
        self.assertEqual({r["revision_id"] for r in obs.stale(self.db, "E")}, {pin, result})

    def test_same_wearer_pair_only(self):
        with self.assertRaises(ValueError):
            obs.add_relationship(self.db, "E", "bad", "surfaces_contrast", ["cuff", "second-coat"])
        obs.add_relationship(self.db, "E", "pair", "surfaces_contrast", ["cuff", "lining"])
        reading = s.assess("surfaces_contrast", dict(both_applications=True, same_state=True,
                           same_dimension=True, different_responses=True, comparable_light=True))
        rev = obs.record(self.db, "E", "pair", "surfaces_contrast", region="edge", author="fixture",
                         rule_revision=self.rules["surfaces_contrast"], method="contrast",
                         evidence=[link(clue="Gloss versus diffuse response")], **reading)
        self.assertEqual([p["entity_id"] for p in obs.detail(self.db, "E", rev)["participants"]],
                         ["cuff", "lining"])
