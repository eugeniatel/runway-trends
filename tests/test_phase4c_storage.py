"""Phase 3 compatibility against a fresh in-memory SQLite connection per test."""

import sqlite3
import unittest

from runway_core import evidence, geometry as g, observations as obs
from runway_core.db import migrate
from tests.test_phase3_observations import fixture, link
from tests.test_phase4c_geometry import mark, scope
from tests.test_phase4c_motion import changes, TRANSITION


class Storage(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        fixture(self.db)
        self.rules = obs.install_rules(self.db)
        for key, definition in g.FEATURES.items():
            if key not in self.rules:
                self.rules[key] = obs.define_rule(self.db, key, definition, author="fixture",
                                                  reason="Synthetic geometry question")
            self.assertEqual(obs.rule(self.db, key)["definition"], definition)
        obs.add_entity(self.db, "E", "a", "panel", "component", "panel", subject_id="A")

    def tearDown(self):
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())
        self.assertFalse(obs.current(self.db, "E", stage="adjudication"))

    def save(self, key, cues, *, target="coat", **kwargs):
        pins = dict(rule_revision=self.rules[key], author="fixture", method="test-v1", origin="software",
                    region="torso", side="central", state_id="approach", evidence=[link(clue="Boundary path")])
        return obs.record(self.db, "E", target, key, **dict(pins, **kwargs), **g.assess(key, cues))

    def test_all_seven_d38_states_persist(self):
        obs.add_relationship(self.db, "E", "junction", "attachment", ["panel", "coat"])
        examples = [
            ("present", dict(visibility="clear", signs=["junction_traced", "joined_edges"]), [link()]),
            ("absent", dict(visibility="clear", signs=["junction_traced", "whole_junction", "separated"],
                            coverage="Entire proposed junction resolved as separate"), [link()]),
            ("indeterminate", dict(visibility="partial", signs=["overlap"]),
             [link(visibility="partial", limitation="Join ends behind sleeve")]),
            ("not_observable", dict(visibility="occluded", limitation="Hidden by tie"),
             [link(visibility="occluded", limitation="Hidden by tie")]),
            ("not_examined", dict(visibility="unexamined"), []),
            ("not_applicable", dict(inapplicable="No host in this configuration"), []),
            ("conflicting", dict(visibility="conflicting"), [link(), link("side", role="challenge")]),
        ]
        previous = None
        for state, cues, links in examples:
            revision = self.save("attachment", cues, target="junction", evidence=links, previous=previous)
            stored = obs.detail(self.db, "E", revision)
            self.assertEqual(stored["status"], state)
            self.assertEqual(stored["stage"], "draft")
            self.assertEqual([p["entity_id"] for p in stored["participants"]], ["coat", "panel"])
            previous = revision

    def test_measured_value_pins_both_edges_and_follows_disputed_view(self):
        one = self.save("geometry_waist", dict(visibility="clear",
                        signs=["torso_edges", "local_minimum", "wider_above", "wider_below"]))
        two = self.save("geometry_line", dict(visibility="clear", signs=["path_traced", "neighboring_surface"]))
        marks = dict(waist=mark("band", [[50, 40], [100, 40]], selection="local_minimum"),
                     reference=mark("lower seam", [[25, 70], [125, 70]]))
        args = dict(readings=dict(waist=one, reference=two), author="fixture", reason="Synthetic ratio",
                    alternatives={"shift lower left": {"reference": [[20, 70], [125, 70]]}})
        def save(s):
            return g.derive_measurement(self.db, "band-v-lower", "narrowing", s, marks, **args)
        args["readings"]["waist"] = two
        with self.assertRaisesRegex(ValueError, "geometric waist"):
            save(scope())
        args["readings"]["waist"] = one
        hardware = self.save("geometry_hardware", dict(visibility="clear", signs=["disc_located"]))
        args["readings"]["reference"] = hardware
        with self.assertRaisesRegex(ValueError, "geometry draft"):
            save(scope())
        args["readings"]["reference"] = two
        for changes_ in [dict(appearance_id="b"), dict(subject_id="B"), dict(side="right"),
                         dict(frame="unrelated"),
                         dict(state_id="turn"), dict(view_id="side"), dict(orientation="back"),
                         dict(source_id="notes"), dict(match_revision=2), dict(region="hem")]:
            with self.assertRaises(ValueError):
                save(scope(**changes_))
        revision = save(scope())
        value = obs.detail(self.db, "E", revision)
        self.assertEqual(value["payload"]["marks"], marks)
        self.assertEqual(value["payload"]["value"], 50)
        self.assertEqual(value["payload"]["reading_revisions"], args["readings"])
        self.assertEqual(len(obs.trace(self.db, "E", revision)), 3)
        evidence.review(self.db, "E", "front", "disputed", "a", expected_revision=1,
                        reviewer="fixture", basis="Different synthetic placket")
        self.assertFalse(obs.detail(self.db, "E", revision)["current"])
        with self.assertRaisesRegex(ValueError, "current"):
            save(scope())

    def test_exact_component_claim_never_becomes_a_visual_finding(self):
        revision = obs.add_claim(self.db, "E", "fixture-claim", source_id="notes", scope="entity",
                                 locator="urn:fixture", statement="Synthetic internal hoop",
                                 author="fixture", reason="Test only", appearance_id="a",
                                 entity_id="panel", region="torso", state_id="approach")
        options = dict(evidence=[], claims=[revision], basis="claim")
        cues = dict(visibility="clear", signs=["exact_scope", "explicit_support"])
        key = "geometry_documentation"
        with self.assertRaises(ValueError):
            self.save(key, cues, **options)
        pin = self.save(key, cues, target="panel", **options)
        self.assertEqual(obs.detail(self.db, "E", pin)["inputs"], [revision])
        self.assertEqual(obs.current(self.db, "E"), [])
        self.assertEqual(obs.current(self.db, "E", basis="claim")[0]["value"], "reported support")

    def test_revised_rule_invalidates_draft_and_blocks_old_pin(self):
        key = "geometry_edge"
        cues = dict(visibility="clear", signs=["perimeter_traced", "straight"])
        reading = self.save(key, cues)
        obs.define_rule(self.db, key, g.FEATURES[key], previous=self.rules[key],
                        author="fixture", reason="Synthetic revision")
        self.assertFalse(obs.detail(self.db, "E", reading)["current"])
        with self.assertRaisesRegex(ValueError, "revision"):
            self.save(key, cues, previous=reading)

    def test_three_state_result_reuses_appearance_and_links_each_reading(self):
        frames = changes()
        packet = dict(event=dict(event_id="E"), states=[], sources=[dict(source_id="film", medium="video",
                      locator="urn:fixture:film")], slots=[])
        for i, state in enumerate(["operation", "fastened"], 3):
            packet["states"].append(dict(appearance_id="a", state_id=state, description=state, ordinal=i))
        for s in frames:
            context = s["scope"]
            packet["slots"].append(dict(slot_id=context["frame"], source_id="film", kind="frame",
                capture_id="walk", start_ms=s["tick"]*10, phase=context["phase"], edit="continuous",
                locator="urn:fixture:film", views=[dict(view_id=context["view_id"], subject_id="foreground",
                                                        usable=True, angle="front")]))
        evidence.intake(self.db, packet)
        for s in frames:
            context = s["scope"]
            evidence.review(self.db, "E", context["view_id"], "matched", "a", reviewer="fixture",
                            state_id=context["state_id"], expected_revision=0, basis="Paired cuff and placket")
        pins = []
        cues = dict(visibility="clear", signs=["layer_origin", "layer_end", "continuous_path"])
        for state, views in [("approach", ["v0"]), ("operation", ["v1"]), ("fastened", ["v2", "v3"])]:
            pins.append(self.save("geometry_length", cues, region="hem", side="left", state_id=state,
                                  evidence=[link(v, "Panel end against band") for v in views]))
        result = g.reconfiguration(frames, **TRANSITION)
        revision = obs.derive(self.db, "E", "transformation", "panel-change", scope="coat",
                              payload=result["payload"], inputs=pins[1:], references=pins[:1],
                              method="fixture-v1", reason="Synthetic tracked change", author="fixture",
                              origin="software")
        stored = obs.detail(self.db, "E", revision)
        self.assertEqual(stored["inputs"], pins[1:]+pins[:1])
        self.assertEqual(stored["payload"]["track"]["samples"], frames)
        self.assertEqual({item["appearance_id"] for item in obs.current(self.db, "E")}, {"a"})
        evidence.review(self.db, "E", "v1", "disputed", "a", expected_revision=1,
                        reviewer="fixture", basis="Operation unclear")
        self.assertFalse(obs.detail(self.db, "E", revision)["current"])
