"""Disposable, synthetic Phase 2–3 fixtures for the styling workflow."""

import sqlite3
import unittest

from runway_core import evidence, observations as obs, styling as s
from runway_core.db import migrate
from runway_core.visual.evidence import MissingInterval
from tests.test_phase3_observations import fixture, link


def tracks(db):
    packet = dict(event={"event_id": "E"}, states=[], slots=[],
                  sources=[dict(source_id="video", medium="video", locator="urn:synthetic:walk")])
    for i, state in enumerate(("start", "adjust", "end")):
        packet["states"].append(dict(appearance_id="a", state_id=state, description=state, ordinal=i + 3))
        packet["slots"].append(dict(slot_id=state, source_id="video", capture_id="walk",
                                    locator="urn:synthetic:" + state, kind="clip",
                                    start_ms=i * 1000, end_ms=i * 1000 + 900, edit="continuous",
                                    views=[dict(view_id=state, subject_id="one", usable=True)]))
    evidence.intake(db, packet)
    for state in ("start", "adjust", "end"):
        evidence.review(db, "E", state, "matched", "a", reviewer="test", state_id=state,
                        expected_revision=0, basis="Synthetic collar and distinctive edging")


class StylingStoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        self.rules = obs.install_rules(self.db)
        for key, rule in s.FEATURES.items():
            if key not in self.rules:
                self.rules[key] = obs.define_rule(self.db, key, rule, author="test",
                                                  reason="Synthetic styling question")
        fixture(self.db)
        for name in ("sleeve", "waist", "inner", "lapel", "fronts"):
            obs.add_entity(self.db, "E", "a", name, "visible_form", name, subject_id="A")
        obs.add_entity(self.db, "E", "a", "bag", "physical_item", "bag", subject_id="A")

    def tearDown(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(obs.current(self.db, "E", stage="adjudication"), [])

    def write(self, entity, feature, cues, clue, *, view="front", state="approach",
              region="waist", links=None, domain=s, **kwargs):
        if feature not in self.rules:
            self.rules[feature] = obs.define_rule(self.db, feature, domain.FEATURES[feature],
                                                  author="test", reason="Synthetic question")
        if links is None:
            links = [link(view, clue)]
        answer = domain.assess(feature, cues)
        return obs.record(self.db, "E", entity, feature, **answer, rule_revision=self.rules[feature],
                          method="synthetic-v1", author="fixture", origin="software", state_id=state,
                          region=region, evidence=links, **kwargs)

    def detail(self, revision):
        return obs.detail(self.db, "E", revision)

    def compare(self, target, **kwargs):
        args = dict(author="test", reference="flat joined fronts", reference_kind="archetype",
                    selection="explicit analytical reference", alignment="same edges at waist",
                    start="fronts meet", retained="edging", change="fronts separated", effect="inner reveal",
                    alternative="change of pose", dimension="presentation", direction="outward",
                    magnitude="qualitative")
        args.update(kwargs)
        return s.derive_transformation(self.db, "E", "change", target=target, **args)

    def test_ambiguous_sleeve_as_tie(self):
        s.add_pair(self.db, "E", "knot", "styling_tied", ["sleeve", "waist"])
        tied = self.write("knot", "styling_tied", dict(visibility="clear", path_traced=True, path="knot"),
                          "Two interlaced ends at waist")
        role = self.write("sleeve", "styling_role",
                          dict(visibility="clear", reference="shirt sleeve", conventional_role="arm covering",
                               observed_role="waist tie", resemblance="cuff", use_cue="knot at waist"),
                          "Cuff-like end, origin hidden")
        self.assertEqual(self.detail(tied)["status"], "present")
        self.assertEqual(self.detail(role)["status"], "indeterminate")
        self.assertEqual(s.configuration(self.db, "E", [tied, role])["status"], "unresolved")
        with self.assertRaises(ValueError):
            self.compare(tied, presentation=role)
        result = self.compare(tied, reference="extended sleeve", start="cuffed form at wrist",
                              retained="cuff-like end", alignment="compare the terminal shape",
                              change="sleeve-like end tied at waist", direction="toward waist",
                              effect="waist emphasis", alternative="purpose-built sash",
                              challenges=[role], unassessable=["component origin"])
        self.assertEqual(self.detail(result)["payload"]["origin"], ["unresolved"])
        self.assertEqual(self.detail(result)["inputs"], [tied, role])
        self.assertIsNone(obs.entity(self.db, "E", "sleeve")["parent_id"])
        self.assertEqual(len(obs.current(self.db, "E")), 2)

    def test_bag_placement_vs_support_and_projected_width(self):
        from runway_core import garments

        s.add_pair(self.db, "E", "width", "styling_bag_projection", ["bag", "coat"])
        placement = dict(visibility="clear", placement="underarm", body_located=True)
        position = self.write("bag", "garments_bag_placement", placement, "Bag beneath arm",
                              region="underarm", side="left", domain=garments)
        support = self.write("bag", "bag_support", placement, "Route obscured",
                             region="underarm", side="left", domain=garments)
        projection = self.write("width", "styling_bag_projection",
                                dict(visibility="clear", first=92, second=77, error=3, unit="px",
                                     endpoints_traced=True, aligned=True, reference_span=60),
                                "Visible edges, same level on outward axis", side="left", region="underarm")
        self.assertEqual(self.detail(position)["value"], "underarm")
        self.assertEqual(self.detail(projection)["value"], "15 px outward (0.25 reference spans)")
        self.assertEqual(self.detail(support)["status"], "indeterminate")
        self.assertEqual(s.configuration(self.db, "E", [position, projection])["status"], "supported")
        self.assertEqual(s.configuration(self.db, "E", [position, support])["status"], "unresolved")

    def test_moving_layers_and_invalidation(self):
        tracks(self.db)
        s.add_pair(self.db, "E", "mobile", "styling_motion", ["fronts", "inner"])
        moving = self.write("mobile", "styling_motion", next(
            e["cues"] for e in s.examples() if e["feature_id"] == "styling_motion"),
            "Outer edge travels relative to center", view="start", state="start")
        args = dict(reference="equal displacement", dimension="motion", start="fixed separation",
                    retained="central edging", change="gap widens", magnitude="11 projected px",
                    effect="larger inner reveal")
        result = self.compare(moving, **args)
        info = self.detail(result)["payload"]
        self.assertEqual(info["relationship"], "analytical_comparison")
        self.assertEqual(info["origin"], ["motion"])
        self.assertEqual(info["target"]["participants"], ["fronts", "inner"])
        self.assertEqual(info["stage"], "draft")
        self.assertEqual([r["revision_id"] for r in obs.trace(self.db, "E", result)], [moving, result])
        evidence.review(self.db, "E", "start", "disputed", "a", reviewer="test",
                        basis="Synthetic identity challenged", expected_revision=1)
        self.assertFalse(self.detail(result)["current"])
        self.assertFalse(self.detail(moving)["current"])
        with self.assertRaises(ValueError):
            self.compare(moving, previous=result, **args)

    def test_earlier_state_vs_demonstrated_intervention(self):
        tracks(self.db)
        start = self.write("fronts", "styling_edges", dict(visibility="clear", both_traced=True,
                           arrangement="meeting"), "Meeting edges", view="start", state="start")
        end = self.write("fronts", "styling_edges", dict(visibility="clear", both_traced=True,
                         arrangement="separated"), "Separated edges", view="end", state="end")
        action = self.write("fronts", "styling_action", dict(visibility="clear", tracked=True,
                            continuous=True, actor="wearer", action="unfastening"),
                            "Wearer unfastens hook", view="adjust", state="adjust")
        args = dict(reference_kind="earlier_state", reference="start", baseline=start)
        contrast = self.compare(end, **args)
        self.assertEqual(self.detail(contrast)["payload"]["origin"], ["unresolved"])
        with self.assertRaises(ValueError):
            s.configuration(self.db, "E", [start, end])
        with self.assertRaises(ValueError):
            self.compare(start, reference_kind="earlier_state", baseline=end, previous=contrast)
        with self.assertRaises(ValueError):
            self.compare(end, transition=start, previous=contrast, **args)
        changed = self.compare(end, transition=action, previous=contrast, **args)
        row = self.detail(changed)
        self.assertEqual(row["inputs"], [end, action, start])
        self.assertEqual(row["payload"]["relationship"], "demonstrated_reconfiguration")
        self.assertEqual(row["payload"]["origin"], ["presentation"])
        self.assertFalse(self.detail(contrast)["current"])

    def test_design_presentation_and_claimed_capability_are_independent(self):
        design = self.write("coat", "styling_operation", dict(visibility="clear", reference="loose lining",
                            operation="integration", aligned=True, retained="contrast lining",
                            change="fixed reversible panel", observed=["constituents", "fixed_join"]),
                            "Traced permanent join", qualifier="integrated panel")
        worn = self.write("coat", "styling_orientation", dict(visibility="clear", reference="outer face",
                          markers=["lining seam", "face pockets"], direction="inside_out", landmarks_matched=True),
                          "Inside face turned outward")
        def claim(scope):
            return obs.add_claim(self.db, "E", scope, source_id="notes", locator="urn:test",
                                 statement="Coat is reversible", scope=scope, author="tester",
                                 reason="Synthetic documentation", entity_id="coat" if scope == "entity" else None,
                                 appearance_id="a" if scope == "entity" else None)
        def capability(pin):
            return self.write("coat", "styling_capability", dict(visibility="clear", configuration="reversible",
                              statement="explicitly_allows", entity_matched=True), "", links=[],
                              basis="claim", claims=[pin])
        with self.assertRaises(ValueError):
            capability(claim("collection"))
        pin = claim("entity")
        possible = capability(pin)
        with self.assertRaises(ValueError):
            self.compare(worn, design=worn)
        revision = self.compare(worn, design=design, presentation=worn, capability=possible,
                                reference="exterior shell", retained="lining panel", change="lining outward",
                                start="lining inside", effect="visible lining", direction="reversed")
        result = self.detail(revision)["payload"]
        self.assertEqual(result["origin"], ["design", "presentation"])
        self.assertIn("capability", result["contributions"])
        self.assertEqual(result["relationship"], "analytical_comparison")
        self.assertIn(pin, [r["revision_id"] for r in obs.trace(self.db, "E", revision)])

    def test_local_order_and_opportunity_roster(self):
        s.add_pair(self.db, "E", "contact", "styling_contact", ["sleeve", "bag"])
        with self.assertRaises(ValueError):
            s.add_pair(self.db, "E", "duplicate", "styling_contact", ["bag", "sleeve"])
        with self.assertRaises(ValueError):
            s.add_pair(self.db, "E", "foreign", "layering", ["bag", "second-coat"])
        roster = []
        for n, part in enumerate(("coat", "inner", "waist", "lapel", "bag", "fronts")):
            key = s.add_pair(self.db, "E", "r" + str(n), "layering", ["sleeve", part])
            eligibility = "disputed" if n == 4 else "ineligible" if n == 5 else "eligible"
            cues = [dict(visibility="clear", boundaries_traced=True, order="first_outside", order_cue="return"),
                    dict(visibility="occluded"), {}, dict(visibility="partial", projection_only=True), {}, {}][n]
            roster.append(dict(relationship_id=key, eligibility=eligibility, basis="Scoped roster", cues=cues))
        def check(candidates, state="approach"):
            return s.pair_opportunities(self.db, "E", "layering", candidates, appearance_id="a",
                                        region="collar", side="left", state_id=state)
        rows = check(roster)
        self.assertEqual([rows[k] for k in ("eligible", "observable", "resolved", "disputed", "ineligible")],
                         [4, 2, 1, 1, 1])
        self.assertEqual([p["answer"]["status"] for p in rows["pairs"]],
                         ["present", "not_observable", "not_examined", "indeterminate",
                          "not_examined", "not_applicable"])
        self.assertIn("disputed", rows["pairs"][4]["answer"]["uncertainty"])
        with self.assertRaises(ValueError):
            check(roster, "unknown")
        with self.assertRaises(ValueError):
            s.add_pair(self.db, "E", "inverse", "layering", ["coat", "sleeve"])
        obs.add_relationship(self.db, "E", "raw", "layering", ["coat", "sleeve"])
        with self.assertRaises(ValueError):
            check(roster + [dict(roster[0], relationship_id="raw")])
        self.assertEqual(obs.current(self.db, "E"), [])
        local = self.write("r0", "layering", roster[0]["cues"], "First covers second", region="collar")
        reverse = self.write("r0", "layering", dict(roster[0]["cues"], order="second_outside",
                             coverage="full edge at waist"), "Second covers first", region="waist")
        self.assertEqual(self.detail(local)["status"], "present")
        self.assertEqual(self.detail(reverse)["status"], "absent")
        inverse = self.write("raw", "layering", dict(roster[0]["cues"], order="second_outside",
                             coverage="complete edge"), "Second covers first", region="collar")
        with self.assertRaisesRegex(ValueError, "one proposition"):
            s.configuration(self.db, "E", [inverse, local])
        obs.define_rule(self.db, "layering", s.FEATURES["layering"], author="test",
                        reason="revised", previous=self.rules["layering"])
        with self.assertRaisesRegex(ValueError, "revised"):
            check(roster)

    def test_competing_family_at_the_declared_level(self):
        obs.add_family(self.db, "E", "F", scope="front", principle="forked points")
        obs.add_family(self.db, "E", "D", level="base_design", parent_id="F",
                       scope="front", principle="forked points and inset pocket")
        cues = dict(visibility="clear", aligned=True, defining=["points"], variation="trim",
                    distinguished=True, competitor="button spacing only", landmarks={"points": "match"})
        coarse = self.write("fronts", "family_membership", cues, "Forked points", family_id="F")
        narrow = dict(cues, defining=["points", "pocket"])
        unknown = self.write("fronts", "family_membership", narrow, "Pocket hidden", family_id="D")
        split = self.write("fronts", "family_membership", dict(narrow, coverage="complete pocket field",
                           landmarks={"points": "match", "pocket": "contradiction"}),
                           "External patch pocket conflicts", view="side", family_id="D", previous=unknown)
        self.assertEqual([self.detail(r)["status"] for r in (coarse, unknown, split)],
                         ["present", "indeterminate", "absent"])
        self.assertEqual(self.detail(split)["family"]["level"], "base_design")
        self.assertEqual(self.detail(coarse)["family"]["level"], "family")
        self.assertEqual(len(obs.current(self.db, "E", feature_id="family_membership")), 2)

    def test_item_specific_report_is_separate_from_visual_contrast(self):
        from runway_core import garments

        claim = obs.add_claim(self.db, "E", "shell", source_id="notes", locator="urn:test",
                              statement="Coat shell uses vinyl in place of wool", scope="entity",
                              entity_id="coat", appearance_id="a", author="test", reason="Synthetic")
        report = self.write("coat", "garments_reported_transformation",
                            dict(basis="claim", visibility="clear", source_scope="entity", exact_match=True,
                                 operation="material substitution", reference="matte coat", component="shell",
                                 location="waist", retained="cut", change="vinyl in place of wool",
                                 result="vinyl shell", observed=["actual_material", "reference_material"]),
                            "", basis="claim", links=[], claims=[claim], domain=garments)
        surface = self.write("coat", "styling_operation", dict(visibility="clear", aligned=True,
                             reference="matte coat", retained="cut", change="glossy surface",
                             operation="apparent_surface_substitution",
                             observed=["reference_surface", "contrasting_surface", "same_form"]),
                             "Glossy field on matched form")
        args = dict(reference="matte coat", dimension="execution", start="matte surface",
                    change="glossy appearance", retained="cut", effect="highlights", direction="more gloss",
                    alternative="different lighting")
        with self.assertRaises(ValueError):
            self.compare(surface, design=surface, **args)
        revision = self.compare(surface, reported_operation=report, **args)
        payload = self.detail(revision)["payload"]
        self.assertEqual(payload["origin"], ["unresolved"])
        self.assertEqual(payload["contributions"]["reported_operation"]["basis"], "claim")
        self.assertEqual(payload["target"]["basis"], "visual")
        self.assertIn(claim, [r["revision_id"] for r in obs.trace(self.db, "E", revision)])

    def test_configuration_rejects_different_projections_and_still_motion(self):
        s.add_pair(self.db, "E", "cover", "interaction", ["lapel", "inner"])
        s.add_pair(self.db, "E", "shift", "styling_motion", ["lapel", "inner"])
        overlap = self.write("cover", "interaction",
                             dict(visibility="clear", targets_matched=True, same_projection=True,
                                  edge="first_interrupts"), "Partial occlusion", qualifier="front")
        opening = self.write("lapel", "styling_opening", dict(visibility="clear", edges_traced=True,
                             shape="v"), "Apparent V", view="side")
        with self.assertRaisesRegex(ValueError, "projection"):
            s.configuration(self.db, "E", [overlap, opening])
        with self.assertRaises(MissingInterval):
            self.write("shift", "styling_motion", next(
                e["cues"] for e in s.examples() if e["feature_id"] == "styling_motion"),
                "One still cannot substantiate supplied temporal cues")
        self.assertEqual(obs.history(self.db, "E", object_id="shift"), [])
        # Even a supported static observation cannot establish motion later.
        with self.assertRaisesRegex(ValueError, "instantaneous"):
            self.compare(overlap, dimension="motion")
        self.assertEqual(obs.history(self.db, "E", kind="transformation"), [])

    def test_d38_round_trip_and_rule_revision(self):
        feature = "layering"
        s.add_pair(self.db, "E", "gap", feature, ["lapel", "inner"])
        cases = [
            ("present", dict(visibility="clear", boundaries_traced=True, order="first_outside",
                             order_cue="return"), [link(clue="Returning edge outside")]),
            ("absent", dict(visibility="clear", boundaries_traced=True, order="separate",
                            order_cue="depth", coverage="full path"), [link(clue="Gap throughout")]),
            ("indeterminate", dict(visibility="partial", projection_only=True),
             [link(visibility="partial", limitation="edge unclear")]),
            ("not_observable", dict(visibility="occluded"),
             [link(visibility="occluded", limitation="covered")]),
            ("not_examined", {}, []),
            ("not_applicable", dict(eligibility="ineligible", eligibility_reason="different regions"), []),
            ("conflicting", dict(visibility="conflicting", alignment_checked=True, readings=["gap", "overlap"]),
             [link(clue="Returning edge outside"), link("side", "Gap", role="challenge")]),
        ]
        for status, cues, links in cases:
            pin = self.write("gap", feature, cues, "", links=links, qualifier="test-" + status)
            self.assertEqual(self.detail(pin)["status"], status)
        self.assertEqual(len(obs.current(self.db, "E")), 7)
        with self.assertRaises(ValueError):
            self.write("gap", feature, cases[-1][1], "", links=[link(), link("crop", role="challenge")])
        with self.assertRaises(ValueError):
            self.write("gap", feature, cases[0][1], "wrong state", view="turn")
        obs.define_rule(self.db, feature, s.FEATURES[feature], author="fixture", reason="new pin",
                        previous=self.rules[feature])
        self.assertFalse(obs.current(self.db, "E"))
        with self.assertRaises(ValueError):
            self.write("gap", feature, cases[0][1], "stale rule")
