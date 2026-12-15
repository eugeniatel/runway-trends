"""Synthetic in-memory Edition 5 measurements. No media or production store."""

from copy import deepcopy
import json

from runway_core import composition, dependencies, measurement, observations, visual
from tests.test_phase5a_measurement import Fixture, META, target


class Composition(Fixture):
    def setUp(self):
        super().setUp()
        self.rules.update(visual.install_rules(self.c, ["garments", "styling", "surfaces"])["revisions"])

    def bind(self, feature, *specs):
        targets, bindings = [], []
        for key, entity, region, *options in specs:
            look = observations.entity(self.c, "E", entity)["appearance_id"]
            side = options[0] if options else "unspecified"
            eligibility = options[1] if len(options) > 1 else "eligible"
            targets.append(target(look, side, eligibility, target_id=key, feature=feature,
                                  region=region, unit="synthetic " + key))
            bindings.append(dict(target_id=key, entity_id=entity))
        self.intake(targets=targets)
        return bindings

    def mark(self, feature, entity, region, value=None, *, status="present", side="unspecified",
             origin="human", **kwargs):
        look = observations.entity(self.c, "E", entity)["appearance_id"]
        fields = dict(feature_id=feature, entity_id=entity, region=region, side=side, value=value, **kwargs)
        assisted = self.read(look, status, stage="assisted", unproposed=True, **fields)
        return self.read(look, status, stage="adjudication", inputs=[assisted], origin=origin, **fields)

    def data(self, roster, *, name="study", scenarios=None, choose="fixed"):
        revision = measurement.measure(self.c, "E", name, roster_revision=roster,
                                       scenarios=scenarios, **META)
        detail = dict(self.detail(revision), scenario=choose)
        return dict(event_id="E", appearances=["a", "b"], questions={"q": detail})

    def result_for(self, data, **kwargs):
        request = dict(question="q", **kwargs)
        before = deepcopy((data, request))
        out = composition.analyze(data, request)
        self.assertEqual((data, request), before)
        self.assertEqual(json.loads(json.dumps(out, allow_nan=False)), out)
        self.assertEqual(out["event_id"], "E")
        result, = out["results"]
        self.assertEqual(result["module"], "composition")
        self.assertEqual(result["question_ids"], ["q"])
        self.assertEqual(result["request"], request)
        self.assertEqual(result["pins"][0], data["questions"]["q"]["pin"])
        self.assertEqual(result["limitations"], out["limitations"])
        return result

    def test_default_look_bounds_missing_side_and_historical_pins(self):
        roster = self.roster(self.sides("a", "b"), unit="appearance")
        obs_id = self.judge(value="Peep aperture")
        self.judge("a", side="right", value="Peep aperture")
        self.judge("b", status="absent")
        data = self.data(roster)
        result = self.result_for(data)
        summary = result["summary"]
        self.assertEqual(summary["unit"], "appearance")
        self.assertEqual(result["support"], ["a"])
        self.assertEqual(result["unresolved"], ["b"])
        self.assertEqual(result["counterexamples"], [])
        counts = summary["counts"]
        self.assertEqual((counts["present"], counts["absent"], counts["unresolved"]), (1, 0, 1))
        self.assertEqual((counts["minimum"], counts["maximum"], counts["resolved_share"]), (.5, 1, 1))
        self.assertEqual(summary["coverage"]["resolution"], .5)
        self.assertEqual(summary["gaps"], {"missing": 1})
        key = summary["members"][0]["slots"][0]
        self.assertEqual(summary["evidence"][key]["observation_pin"], dependencies.observation("E", obs_id))
        self.assertEqual(summary["evidence"][key]["evidence"][0]["view_id"], "v-a")
        self.assertEqual(result, self.result_for(json.loads(json.dumps(data))))
        result["summary"]["evidence"][key]["evidence"].clear()
        self.assertTrue(data["questions"]["q"]["payload"]["inputs"][0]["evidence"])

    def test_repeated_regions_count_once_and_keep_all_revisions(self):
        feature = "bag_support"
        keys = self.bind(feature, ("1", "shoe-a", "strap"), ("2", "shoe-a", "handle"),
                         ("3", "shoe-b", "strap"))
        for part in ("strap", "handle"):
            self.mark(feature, "shoe-a", part, "Shared support")
        self.mark(feature, "shoe-b", "strap", status="absent")
        data = self.data(self.roster(keys, feature_id=feature))
        result = self.result_for(data)
        self.assertEqual(result["summary"]["grain"], "bag_in_state")
        self.assertEqual(result["summary"]["counts"]["resolved_share"], .5)
        self.assertEqual(result["counterexamples"], ["b"])
        self.assertEqual(len(result["summary"]["members"][0]["revisions"]), 2)
        cat = self.result_for(data, kind="categorical")
        self.assertNotEqual(cat["id"], result["id"])
        desc = cat["summary"]["description"]
        self.assertEqual((desc["used"], desc["absent"], desc["coverage"]), (1, 1, .5))
        self.assertEqual(desc["distribution"]["Shared support"]["count"], 1)
        self.assertEqual(desc["distribution"]["Shared support"]["share"], 1)

    def test_condition_on_visibility_and_resolution_separately(self):
        keys = self.targets(*(target(look, side) for look in ("a", "b") for side in ("left", "right")))
        self.judge("a")
        self.judge("a", side="right", status="absent")
        self.judge("b", status="not_observable")
        self.judge("b", side="right", status="indeterminate")
        data = self.data(self.roster(keys, unit="side"))
        summary = self.result_for(data)["summary"]
        self.assertEqual((summary["counts"]["minimum"], summary["counts"]["maximum"]), (.25, .75))
        self.assertEqual(summary["conditional"]["resolved"], dict(present=1, denominator=2, share=.5))
        self.assertEqual(summary["conditional"]["observable"],
                         dict(present=1, denominator=3, unresolved=1, minimum=1/3,
                              maximum=2/3, resolution=2/3))
        # Joins use slot IDs, independently of list order.
        payload = data["questions"]["q"]["payload"]
        payload["inputs"].reverse()
        self.assertEqual(self.result_for(data)["summary"], summary)
        payload["reports"]["fixed"]["opportunities"].reverse()
        self.assertEqual(self.result_for(data)["summary"], summary)
        payload["reports"]["fixed"]["counts"]["minimum"] = 1
        with self.assertRaisesRegex(ValueError, "proportions"):
            self.result_for(data)

    def test_styling_opportunities_two_contexts_keep_scenario_scope(self):
        feature = "styling_partial_tuck"
        specs = []
        for number, (look, eligibility) in enumerate((("a", "eligible"), ("a", "unknown"),
                                                       ("b", "unknown"), ("b", "excluded"))):
            target_id = str(number)
            self.entity(look, "edge" + target_id, "component")
            pair = observations.add_relationship(self.c, "E", "pair" + target_id, feature,
                                                 ["shoe-" + look, "edge" + target_id])
            specs.append((target_id, pair, "waist", "unspecified", eligibility))
        keys = self.bind(feature, *specs)
        self.mark(feature, "pair0", "waist", "partial tuck")
        self.mark(feature, "pair1", "waist", status="absent")
        self.mark(feature, "pair2", "waist", status="not_observable")
        self.mark(feature, "pair3", "waist", "partial tuck")
        roster = self.roster(keys, feature_id=feature, unit="pair")
        scenarios = {"broad": {"1": True, "2": True}, "narrow": {"1": False, "2": False}}
        data = self.data(roster, scenarios=scenarios, choose="broad")
        broad = self.result_for(data)
        self.assertEqual((broad["support"], broad["counterexamples"], broad["unresolved"]),
                         (["a"], ["a"], ["b"]))
        counts = broad["summary"]["counts"]
        self.assertEqual((counts["eligible"], counts["observable"], counts["resolved"]), (3, 2, 2))
        self.assertEqual((counts["minimum"], counts["maximum"], counts["resolved_share"]), (1/3, 2/3, .5))
        self.assertEqual(broad["summary"]["excluded"], ["3"])
        excluded, = [row for row in broad["summary"]["evidence"].values() if row["target_id"] == "3"]
        self.assertEqual((excluded["status"], excluded["recorded_status"]), ("not_applicable", "present"))
        data["questions"]["q"]["scenario"] = "narrow"
        narrow = self.result_for(data)
        self.assertNotEqual(narrow["id"], broad["id"])
        self.assertEqual(narrow["summary"]["exclusions"], {"roster": 1, "scenario": 2})
        self.assertEqual(narrow["summary"]["assignment"], scenarios["narrow"])
        self.assertEqual(narrow["summary"]["coverage"]["eligible"], 1)
        self.assertEqual(narrow["summary"]["counts"]["minimum"], 1)
        self.assertEqual(narrow["summary"]["coverage"]["only_inapplicable"], ["b"])
        self.assertEqual(narrow["unresolved"], [])

    def test_component_and_physical_owner_are_not_interchangeable(self):
        feature = "surfaces_leather_like"
        for part in ("body", "trim"):
            observations.add_entity(self.c, "E", "a", part, "component", part,
                                    subject_id="subject-a", parent_id="shoe-a")
            self.mark(feature, part, "whole")
        keys = self.bind(feature, ("main", "body", "whole"), ("decoration", "trim", "whole"))
        parts = self.data(self.roster(keys, feature_id=feature, unit="component"))
        pin = self.mark("garments_independence", "shoe-a", "whole", "Independent garment")
        item = self.data(self.roster([dict(k, independence_revision=pin) for k in keys],
                                     feature_id=feature, unit="physical_item", name="items"), name="items")
        for data, unit, count in ((parts, "component", 2), (item, "physical_item", 1)):
            result = self.result_for(data)
            self.assertEqual(result["summary"]["unit"], unit)
            self.assertEqual(result["summary"]["counts"]["present"], count)
            self.assertEqual(result["support"], ["a"])
            self.assertEqual(result["summary"]["coverage"]["no_member"], ["b"])
        with self.assertRaisesRegex(ValueError, "design"):
            self.result_for(item, unit="design")

    def test_no_estimate_for_empty_roster_or_inapplicable_members(self):
        empty = self.data(self.roster())
        keys = self.targets(target("a", eligibility="excluded"), target("b"))
        self.judge("b", status="not_applicable")
        excluded = self.data(self.roster(keys, name="excluded"), name="excluded")
        for data, n in ((empty, 0), (excluded, 2)):
            result = self.result_for(data)
            counts = result["summary"]["counts"]
            self.assertEqual((counts["eligible"], counts["not_applicable"]), (0, n))
            self.assertTrue(all(counts[k] is None for k in ("minimum", "maximum", "coverage", "resolved_share")))
            self.assertEqual(result["support"] + result["counterexamples"] + result["unresolved"], [])
            description = self.result_for(data, kind="categorical")["summary"]["description"]
            self.assertEqual(description["distribution"], {})
            self.assertIsNone(description["coverage"])

    def test_withheld_ordinal_has_separate_conditional_distribution(self):
        feature = "garments_shoulder_coverage"
        keys = self.bind(feature, ("1", "shoe-a", "shoulder", "left"),
                         ("2", "shoe-a", "shoulder", "right"), ("3", "shoe-b", "shoulder", "left"),
                         ("4", "shoe-b", "shoulder", "right", "excluded"))
        for look, side, value in (("a", "left", "full"), ("a", "right", "none"),
                                  ("b", "left", "full"), ("b", "right", "none")):
            self.mark(feature, "shoe-" + look, "shoulder", value, side=side)
        data = self.data(self.roster(keys, feature_id=feature, unit="side"))
        prevalence = self.result_for(data)
        self.assertTrue(prevalence["summary"]["withheld_reason"])
        self.assertIsNone(prevalence["summary"]["conditional"])
        self.assertEqual(prevalence["support"], [])
        self.assertEqual(prevalence["unresolved"], ["a", "b"])
        cat = self.result_for(data, kind="categorical")
        self.assertEqual(cat["summary"]["counts"], prevalence["summary"]["counts"])
        self.assertIsNone(cat["summary"]["counts"]["minimum"])
        distribution = cat["summary"]["description"]["distribution"]
        self.assertEqual(distribution["full"]["count"], 2)
        self.assertEqual(distribution["none"]["count"], 1)
        self.assertEqual(distribution["full"]["share_of_contributing_looks"], 1)
        self.assertEqual(distribution["full"]["occurrence_share"], 2/3)
        self.assertEqual(distribution["full"]["equal_look_share"], .75)
        with self.assertRaises(ValueError):
            self.result_for(data, kind="numeric", dimension="shoulder", scale="level")
        grouped = self.data(self.roster(keys, feature_id=feature, unit="appearance", name="look"), name="look")
        with self.assertRaisesRegex(ValueError, "direct"):
            self.result_for(grouped, kind="categorical")

    def test_identity_has_one_declared_resolution(self):
        feature = "garments_identity"
        keys = self.bind(feature, ("one", "shoe-a", "whole"), ("two", "shoe-b", "whole"))
        self.mark(feature, "shoe-a", "whole", "Western shirt")
        self.mark(feature, "shoe-b", "whole", "garment > upper-body garment > shirt or blouse",
                  alternatives=["shirt", "blouse"])
        data = self.data(self.roster(keys, feature_id=feature))
        with self.assertRaisesRegex(ValueError, "depth"):
            self.result_for(data, kind="categorical")
        broad = self.result_for(data, kind="categorical", depth=2)
        specific = self.result_for(data, kind="categorical", depth=3)
        self.assertEqual(broad["summary"]["description"]["used"], 2)
        self.assertEqual(specific["summary"]["description"]["used"], 1)
        self.assertEqual(specific["unresolved"], ["b"])
        self.assertEqual(list(specific["summary"]["description"]["distribution"]),
                         ["garment > upper-body garment > shirt"])

    def test_specific_prevalence_and_unqualified_descriptions_do_not_cross(self):
        keys = self.targets(target("a"), target("b"))
        self.judge("a", value="Peep aperture")
        self.judge("b", value="Partial opening")
        data = self.data(self.roster(keys, value="Peep aperture"))
        result = self.result_for(data)
        self.assertEqual((result["support"], result["unresolved"]), (["a"], ["b"]))
        cat = self.result_for(data, kind="categorical")
        self.assertEqual(cat["support"], ["a", "b"])
        self.assertEqual(cat["summary"]["counts"], result["summary"]["counts"])
        self.assertEqual(cat["summary"]["description"]["distribution"]["Peep aperture"]["share"], .5)

    def test_multilabel_repeated_aliases_and_overlapping_supports(self):
        feature = "garments_bag_other_load"
        keys = self.bind(feature, ("1", "shoe-a", "handle"), ("2", "shoe-a", "strap"),
                         ("3", "shoe-b", "body"))
        self.mark(feature, "shoe-a", "handle", "direct grip, wrist")
        self.mark(feature, "shoe-a", "strap", '["wrist", "direct grip"]')
        self.mark(feature, "shoe-b", "body", "wrist")
        data = self.data(self.roster(keys, feature_id=feature))
        result = self.result_for(data, kind="multilabel")
        self.assertIsNone(result["summary"]["counts"]["resolved_share"])
        desc = result["summary"]["description"]
        self.assertTrue(desc["overlapping"])
        self.assertEqual(desc["used"], 2)
        self.assertEqual(desc["distribution"]["wrist"]["share"], 1)
        self.assertEqual(desc["distribution"]["direct grip"]["share"], .5)
        self.assertEqual(desc["distribution"]["wrist"]["equal_look_share"], .75)
        self.assertEqual([x["share"] for x in desc["label_sets"]], [.5, .5])
        with self.assertRaises(ValueError):
            self.result_for(data, kind="categorical")

    def test_conflicting_values_partial_and_unsupported_reviews_remain_open(self):
        feature = "garments_bag_scale"
        self.entity("b", "other")
        keys = self.bind(feature, ("1", "shoe-a", "handle"), ("2", "shoe-a", "bag"),
                         ("3", "shoe-b", "bag"), ("4", "other", "bag"))
        self.mark(feature, "shoe-a", "handle", "mini")
        self.mark(feature, "shoe-a", "bag", "small")
        self.mark(feature, "shoe-b", "bag", "mini", alternatives=["micro"])
        self.mark(feature, "other", "bag", "mini", origin="machine")
        data = self.data(self.roster(keys, feature_id=feature))
        result = self.result_for(data, kind="categorical")
        self.assertEqual(result["unresolved"], ["a", "b"])
        self.assertEqual(result["support"], [])
        desc = result["summary"]["description"]
        self.assertEqual((desc["used"], desc["unresolved"], desc["eligible"]), (0, 3, 3))
        self.assertEqual([r["reason"] for r in desc["gaps"]],
                         ["unreconciled_descriptions", "incomplete_or_unsupported_value", "not_examined"])
        for row in result["summary"]["evidence"].values():
            if row["target_id"] == "4":
                self.assertNotIn("value", row)

    def dimensions(self, values):
        feature = "garments_bag_dimension"
        specs = []
        for i, value in enumerate(values):
            look = "b" if i else "a"
            entity = "bag-" + str(i)
            self.entity(look, entity)
            specs.append((str(i), entity, "whole"))
            if value is None:
                continue
            pin = observations.add_claim(self.c, "E", "source-" + str(i), scope="entity",
                                         source_id="studio", locator="urn:synthetic:" + str(i),
                                         statement="Synthetic " + value, entity_id=entity,
                                         appearance_id=look, **META)
            self.mark(feature, entity, "whole", value, basis="claim", evidence=[], claims=[pin])
        bindings = self.bind(feature, *specs)
        return self.data(self.roster(bindings, feature_id=feature, basis="claim"))

    def test_claim_quantities_preserve_gaps_and_attribution(self):
        data = self.dimensions(["width 10 cm", "width 50 cm", "width 15.00 cm", None])
        result = self.result_for(data, kind="numeric", dimension="width", scale="cm")
        summary = result["summary"]
        self.assertEqual(summary["basis"], "claim")
        self.assertIsNone(summary["counts"]["maximum"])
        self.assertIsNone(summary["coverage"]["evidence_coverage"])
        self.assertEqual(result["support"], ["a", "b"])
        self.assertEqual(result["unresolved"], ["b"])
        desc = summary["description"]
        self.assertEqual((desc["minimum"], desc["median"], desc["maximum"], desc["mean"]),
                         (10, 15, 50, 25))
        self.assertEqual((desc["used"], desc["eligible"], desc["coverage"]), (3, 4, .75))
        rows = [r for r in summary["evidence"].values() if "claims" in r]
        self.assertEqual(rows[-1]["value"], "width 15.00 cm")
        self.assertEqual(rows[-1]["claims"][0]["kind"], "claim")

    def test_reject_mixed_units(self):
        data = self.dimensions(["width 10 cm", "width 20 mm"])
        with self.assertRaisesRegex(ValueError, "different dimensions or units"):
            self.result_for(data, kind="numeric", dimension="width", scale="cm")

    def test_reject_mixed_dimensions(self):
        data = self.dimensions(["width 10 cm", "height 25 cm"])
        with self.assertRaisesRegex(ValueError, "different dimensions or units"):
            self.result_for(data, kind="numeric", dimension="width", scale="cm")

    def test_refuse_numeric_overflow(self):
        data = self.dimensions(["width 1e400 cm"])
        with self.assertRaisesRegex(ValueError, "finite"):
            self.result_for(data, kind="numeric", dimension="width", scale="cm")

    def test_projection_uses_matched_ratios_and_keeps_absence_out_of_mean(self):
        feature = "styling_extension"
        specs = []
        for i, (look, value) in enumerate((("a", "10 px below (0.5 reference spans)"),
                                           ("a", "20 px below (0.25 reference spans)"),
                                           ("b", "40 px below"), ("b", None))):
            part = "edge-" + str(i)
            self.entity(look, part, "component")
            pair = observations.add_relationship(self.c, "E", "pair-" + str(i), feature,
                                                 [part, "shoe-" + look])
            specs.append((str(i), pair, "hem"))
            self.mark(feature, pair, "hem", value, status="present" if value else "absent")
        keys = self.bind(feature, *specs)
        data = self.data(self.roster(keys, feature_id=feature, unit="pair"))
        args = dict(kind="numeric", dimension="below", scale="px", protocol="front hem to ankle, cuff span")
        with self.assertRaisesRegex(ValueError, "matched"):
            self.result_for(data, **args)
        result = self.result_for(data, matched_endpoints=True, **args)
        desc = result["summary"]["description"]
        self.assertEqual((desc["mean"], desc["median"], desc["value_unit"]), (.375, .375, "reference spans"))
        self.assertEqual((desc["used"], desc["absent"], desc["unresolved"]), (2, 1, 1))
        self.assertEqual(result["counterexamples"], ["b"])
        self.assertEqual(result["unresolved"], ["b"])

    def test_stale_mistyped_and_tampered_measurements_fail_closed(self):
        keys = self.targets(target("a"), target("b"))
        self.judge(value="Peep aperture")
        data = self.data(self.roster(keys))
        for field, value in (("scenario", "other"), ("pin", dependencies.observation("E", 2)),
                             ("current", False), ("event_id", "Other")):
            changed = deepcopy(data)
            changed["questions"]["q"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.result_for(changed)
        for field, value in (("origin", "machine"), ("stage", "draft"), ("review_pins", [])):
            changed = deepcopy(data)
            changed["questions"]["q"]["payload"]["inputs"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.result_for(changed)
        self.match("a", "disputed", 1)
        data["questions"]["q"] = dict(self.detail(data["questions"]["q"]["revision"]), scenario="fixed")
        with self.assertRaisesRegex(ValueError, "current"):
            self.result_for(data)

    def test_unmapped_targets_withhold_counts_and_descriptions(self):
        feature = "garments_bag_scale"
        bindings = self.bind(feature, ("1", "shoe-a", "body"), ("2", "shoe-b", "body"))
        self.mark(feature, "shoe-a", "body", "small")
        data = self.data(self.roster(bindings[:1], feature_id=feature))
        result = self.result_for(data)
        self.assertIsNone(result["summary"]["counts"]["minimum"])
        self.assertEqual(result["summary"]["gaps"], {"unmapped": 1})
        self.assertEqual(result["support"], [])
        with self.assertRaisesRegex(ValueError, "unmapped"):
            self.result_for(data, kind="categorical")

    def areas(self):
        feature = "surfaces_motif"
        self.intake(states=[dict(appearance_id=k, state_id="walk", description="Synthetic front")
                            for k in ("a", "b")])
        for look in ("a", "b"):
            self.match(look, "matched", 1, "walk")
            self.entity(look, "panel-" + look, "component")
        keys = self.bind(feature, ("1", "panel-a", "left patch"), ("2", "panel-a", "right patch"),
                         ("3", "panel-b", "body"))
        self.mark(feature, "panel-a", "left patch", match=2, state_id="walk")
        self.mark(feature, "panel-a", "right patch", match=2, state_id="walk")
        self.mark(feature, "panel-b", "body", status="absent", match=2, state_id="walk")
        data = self.data(self.roster([dict(k, state_id="walk") for k in keys],
                                     feature_id=feature, unit="appearance"))
        slots = [r["slot_id"] for r in data["questions"]["q"]["payload"]["inputs"]]
        masks = {slots[0]: dict(confirmed=[[[1, 0, 0, 0]]], possible=[[[1, 0, 1, 0]]]),
                 slots[1]: dict(confirmed=[[[1, 1, 0, 0]]], possible=[[[0, 0, 1, 0]]])}
        common = dict(protocol="full front", state_id="walk", match_revision=2, comparable=True)
        a = dict(common, appearance_id="a", view_id="v-a", domain=[[1, 1, 1, 1]], masks=masks)
        b = dict(common, appearance_id="b", view_id="v-b", domain=[[1] * 8],
                 masks={slots[2]: dict(confirmed=[], possible=[])})
        return data, dict(kind="visual_coverage", protocol="full front", projections=[a, b])

    def test_area_union_equal_look_and_pooled_differ(self):
        data, request = self.areas()
        result = self.result_for(data, **request)
        self.assertEqual(result["pins"][1:], [dependencies.match("E", "v-a", 2),
                                              dependencies.match("E", "v-b", 2)])
        self.assertEqual(result["support"], ["a"])
        self.assertEqual(result["counterexamples"], ["b"])
        self.assertEqual(result["unresolved"], ["a"])
        self.assertEqual(result["summary"]["analysis_unit"], "projected_pixel")
        area = result["summary"]["visual_coverage"]
        self.assertEqual(area["views"]["a"]["coverage"]["confirmed"], 2)
        self.assertEqual(area["equal_look"], [.25, .375])
        self.assertEqual(area["pooled"], dict(confirmed=2, unresolved=1, total=12, lower=2/12, upper=3/12))
        self.assertEqual(area["coverage"], 1)
        # A matched negative for just the scoped region does not settle
        # appearance-wide prevalence in the original Phase 5 measurement.
        self.assertEqual(result["summary"]["counts"]["absent"], 0)

    def test_incomparable_missing_or_empty_area_never_contributes_zero(self):
        data, request = self.areas()
        request["projections"][1]["protocol"] = "detail"
        result = self.result_for(data, **request)
        area = result["summary"]["visual_coverage"]
        self.assertEqual(area["skipped"], {"b": "incomparable"})
        self.assertEqual(area["equal_look"], [.5, .75])
        self.assertEqual(area["eligible_sensitivity"], [.25, .875])
        self.assertEqual(area["pooled"]["total"], 4)
        self.assertEqual(result["unresolved"], ["a", "b"])
        request["projections"].pop()
        request["projections"][0]["domain"] = [[0, 0, 0, 0]]
        result = self.result_for(data, **request)
        area = result["summary"]["visual_coverage"]
        self.assertEqual(area["skipped"], {"a": "no visible domain", "b": "missing"})
        self.assertEqual(area["equal_look"], [None, None])
        self.assertEqual(area["eligible_sensitivity"], [0, 1])
        self.assertIsNone(area["pooled"]["lower"])
        self.assertEqual(result["support"] + result["counterexamples"], [])

    def test_area_rejects_wrong_match_state_omitted_slot_or_duplicate_look(self):
        data, request = self.areas()
        for name, value in (("view_id", "v-b"), ("match_revision", 1), ("state_id", "finale"),
                            ("masks", {}), ("appearance_id", "other")):
            changed = deepcopy(request)
            changed["projections"][0][name] = value
            with self.subTest(field=name), self.assertRaises(ValueError):
                self.result_for(data, **changed)
        with self.assertRaises(ValueError):
            self.result_for(data, **dict(request, projections=request["projections"] * 2))
        masks = request["projections"][1]["masks"]
        next(iter(masks.values()))["confirmed"] = [[[1] * 8]]
        with self.assertRaisesRegex(ValueError, "contradict"):
            self.result_for(data, **request)
