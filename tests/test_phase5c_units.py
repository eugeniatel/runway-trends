"""Synthetic Phase 5C membership, provenance and D44 regressions."""

from runway_core import evidence, measurement as m, observations as obs, visual
from runway_core.measurement import counts
from tests.test_phase5a_measurement import Fixture, META, target


class Units(Fixture):
    def setUp(self):
        super().setUp()
        self.rules.update(visual.install_rules(self.c, ["garments", "styling", "surfaces"])["revisions"])

    def bind(self, feature, *specs):
        targets, bindings = [], []
        for key, entity, region, *args in specs:
            side, eligibility = (args + ["eligible"])[:2] if args else ("unspecified", "eligible")
            look = obs.entity(self.c, "E", entity)["appearance_id"]
            targets.append(target(look, side, eligibility, feature=feature, target_id=key,
                                  region=region, unit="operator label " + key))
            bindings.append(dict(target_id=key, entity_id=entity))
        self.intake(targets=targets)
        return bindings

    def mark(self, feature, entity, region, status="present", *, side="unspecified", value=None,
             origin="human", **kwargs):
        look = obs.entity(self.c, "E", entity)["appearance_id"]
        data = dict(feature_id=feature, entity_id=entity, region=region, side=side, value=value, **kwargs)
        review = self.read(look, status, stage="assisted", unproposed=True, **data)
        return self.read(look, status, stage="adjudication", inputs=[review], origin=origin, **data)

    def test_bag_regions_share_one_unit_and_keep_every_link(self):
        f = "bag_support"
        self.entity("a", "other")
        self.intake(states=[dict(appearance_id="a", state_id="walk", description="Walking")],
                    slots=[dict(slot_id="also", source_id="studio", kind="photo", locator="urn:extra",
                                views=[dict(view_id="detail", subject_id="wearer", usable=True)])])
        self.match("a", "matched", 1, "walk")
        evidence.review(self.c, "E", "detail", "matched", "a", reviewer="align", basis="fixture",
                        expected_revision=0, state_id="walk")
        bindings = self.bind(f, ("1", "shoe-a", "underarm"), ("2", "shoe-a", "strap"),
                             ("3", "other", "underarm"))
        bindings = [dict(s, state_id="walk") for s in bindings]
        r = self.roster(bindings, feature_id=f)
        links = [dict(view_id=view, match_revision=rev, visibility="clear", clue="synthetic load")
                 for view, rev in (("v-a", 2), ("detail", 1))]
        pins = [self.mark(f, "shoe-a", region, value="Shared support", evidence=links, state_id="walk")
                for region in ("underarm", "strap")]
        report = self.result(r)
        self.assertEqual((report["counts"]["eligible"], report["counts"]["present"]), (2, 1))
        self.assertEqual(report["counts"]["missing_ids"], ["3"])
        self.assertEqual(report["members"][0]["revisions"], pins)
        self.assertEqual(report["target_descriptions"], {"Shared support": 2})
        self.assertEqual([len(s["evidence"]) for s in m.calculate(self.c, "E", r)["inputs"]], [2, 2, 0])
        self.mark(f, "other", "underarm", value="Shoulder support", state_id="walk", match=2)
        self.assertEqual(self.result(r)["counts"]["present"], 2)
        looks = self.roster(bindings, name="looks", feature_id=f, unit="appearance")
        self.assertEqual(self.result(looks)["counts"]["present"], 1)
        saved = m.measure(self.c, "E", "load", roster_revision=r, **META)
        self.match("a", "disputed", 2)
        self.assertFalse(self.detail(saved)["current"])
        self.assertEqual(self.result(r)["counts"]["present"], 0)

    def test_states_separate_and_same_state_conflict_not_a_vote(self):
        f = "bag_support"
        self.intake(states=[dict(appearance_id="a", state_id=k, description=k) for k in ("walk", "other")])
        self.match("a", "matched", 1, "walk")
        bindings = self.bind(f, ("1", "shoe-a", "body"), ("2", "shoe-a", "handle"),
                             ("3", "shoe-a", "change"))
        bindings[2]["state_id"] = "other"
        with self.assertRaisesRegex(ValueError, "unspecified"):
            self.roster(bindings, feature_id=f)
        for slot in bindings[:2]:
            slot["state_id"] = "walk"
        r = self.roster(bindings, feature_id=f)
        self.mark(f, "shoe-a", "body", state_id="walk", match=2)
        self.mark(f, "shoe-a", "handle", "absent", state_id="walk", match=2)
        result = self.result(r)["counts"]
        self.assertEqual((result["eligible"], result["conflicting"], result["not_examined"]), (2, 1, 1))
        self.assertIsNone(result["resolved_share"])

    def test_one_conditional_bag_cannot_split_over_aliases(self):
        f = "bag_support"
        bindings = self.bind(f, ("1", "shoe-a", "body", "left", "unknown"),
                             ("2", "shoe-a", "strap", "left", "unknown"))
        r = self.roster(bindings, feature_id=f)
        self.mark(f, "shoe-a", "body", side="left")
        with self.assertRaises(ValueError):
            m.calculate(self.c, "E", r, scenarios={"split": {"1": True, "2": False}})
        alternatives = {"bag": {"1": True, "2": True}, "other": {"1": False, "2": False}}
        reports = m.calculate(self.c, "E", r, scenarios=alternatives)["reports"]
        self.assertEqual(reports["bag"]["counts"]["minimum"], 1)
        self.assertEqual(reports["bag"]["counts"]["eligible"], 1)
        self.assertEqual(reports["other"]["counts"]["eligible"], 0)
        self.assertIsNone(reports["other"]["counts"]["maximum"])

    def test_generic_reversed_color_pair_cannot_inflate_denominator(self):
        f = "styling_color_match"
        self.entity("a", "field", "region")
        for rid, pair in (("one", ["shoe-a", "field"]), ("two", ["field", "shoe-a"])):
            obs.add_relationship(self.c, "E", rid, f, pair)
        bindings = self.bind(f, ("1", "one", "stripe"), ("2", "two", "stripe"))
        for unit in ("target", "pair", "appearance"):
            with self.subTest(unit=unit), self.assertRaisesRegex(ValueError, "inverse"):
                self.roster(bindings, feature_id=f, unit=unit, qualifier="family")
        # There is no evidence that an unmapped label is another pair.
        r = self.roster(bindings[:1], feature_id=f, qualifier="family")
        self.mark(f, "one", "stripe", value="family match", qualifier="family")
        result = self.result(r)
        self.assertEqual(result["gaps"], {"unmapped": 1})
        self.assertTrue(result["withheld_reason"])
        self.assertIsNone(result["counts"]["minimum"])

    def test_directed_interfaces_keep_order_and_location(self):
        self.entity("a", "shirt")
        obs.add_relationship(self.c, "E", "directed", "layering", ["shirt", "shoe-a"])
        keys = self.bind("layering", ("body", "directed", "torso"), ("tip", "directed", "collar"))
        r = self.roster(keys, feature_id="layering", unit="pair")
        self.mark("layering", "directed", "torso", "absent")
        self.mark("layering", "directed", "collar", value="first outside second")
        report = self.result(r)
        self.assertEqual((report["counts"]["eligible"], report["counts"]["minimum"]), (2, 0.5))
        self.assertEqual(report["opportunities"][1]["participants"], ["shirt", "shoe-a"])
        roster = self.detail(r)["payload"]
        data = counts.inputs(self.c, "E", roster)
        for bad in (data[:1], data * 2, [data[0], dict(data[1], participants=["shoe-a", "shirt"])]):
            with self.assertRaises(ValueError):
                counts._report(roster, bad, {})

    def test_one_assembly_not_three_pairs_and_no_physical_item_inference(self):
        f = "garments_assembly"
        self.entity("a", "shell", "visible_form")
        self.entity("a", "pouch", "visible_form")
        group = ["shoe-a", "shell", "pouch"]
        obs.add_relationship(self.c, "E", "arrangement", f, group)
        keys = self.bind(f, ("one", "arrangement", "connector"))
        r = self.roster(keys, feature_id=f, unit="assembly")
        self.mark(f, "arrangement", "connector", value="connected")
        report = self.result(r)
        self.assertEqual(report["counts"]["present"], 1)
        self.assertEqual(report["opportunities"][0]["participants"], group)
        with self.assertRaises(ValueError):
            self.roster(keys, feature_id=f, unit="physical_item", name="wrong")
        obs.add_relationship(self.c, "E", "reversed", f, list(reversed(group)))
        keys += self.bind(f, ("two", "reversed", "handle"))
        with self.assertRaisesRegex(ValueError, "inverse"):
            self.roster(keys, feature_id=f, unit="assembly", name="again")

    def test_partial_form_inventory_never_excludes_skirt(self):
        f = "form_presence"
        obs.add_entity(self.c, "E", "b", "look-b", "appearance", "whole look")
        keys = self.bind(f, ("shirt", "shoe-a", "whole"), ("whole", "look-b", "whole"))
        self.mark(f, "shoe-a", "whole", "absent", qualifier="skirt")
        self.mark(f, "look-b", "whole", "absent", qualifier="skirt")
        for unit in ("target", "appearance"):
            r = self.roster(keys, feature_id=f, qualifier="skirt", unit=unit, name=unit)
            report = self.result(r)
            self.assertEqual((report["counts"]["absent"], report["counts"]["unresolved"]), (1, 1))
            self.assertEqual(report["opportunities"][0]["status"], "absent")
            self.assertEqual(report["members"][0]["status"], "indeterminate")

    def test_multiple_integrated_forms_count_one_look(self):
        f = "form_presence"
        for key in ("left-panel", "right-panel"):
            self.entity("a", key, "visible_form")
            self.mark(f, key, "edge", qualifier="skirt", value="skirt")
        keys = self.bind(f, ("one", "left-panel", "edge"), ("two", "right-panel", "edge"))
        for unit, expected in (("appearance", 1), ("visible_form", 2)):
            r = self.roster(keys, feature_id=f, qualifier="skirt", unit=unit, name=unit)
            self.assertEqual(self.result(r)["counts"]["present"], expected)

    def test_shoulder_descriptions_are_not_binary_prevalence(self):
        f = "garments_shoulder_coverage"
        keys = self.bind(f, ("a", "shoe-a", "shoulder", "left"), ("b", "shoe-b", "shoulder", "right"))
        self.mark(f, "shoe-a", "shoulder", side="left", value="full")
        self.mark(f, "shoe-b", "shoulder", side="right", value="none")
        descriptive = self.result(self.roster(keys, feature_id=f))
        self.assertEqual(descriptive["target_descriptions"], {"full": 1, "none": 1})
        self.assertEqual(descriptive["counts"]["present"], 0)
        self.assertTrue(descriptive["withheld_reason"])
        self.assertIsNone(descriptive["counts"]["maximum"])
        r = self.roster(keys, feature_id=f, unit="side", name="specific", value="full")
        report = self.result(r)
        self.assertEqual((report["counts"]["present"], report["counts"]["absent"]), (1, 1))
        self.assertEqual(report["counts"]["resolved_share"], 0.5)
        self.assertEqual(report["members"][1]["status"], "absent")
        self.assertEqual(report["opportunities"][1]["value"], "none")
        with self.assertRaises(ValueError):
            self.roster(keys, feature_id=f, name="typo", value="not a level")

    def test_unseen_opposite_side_does_not_establish_negative(self):
        f = "garments_side_presence"
        keys = self.bind(f, ("left", "subject-a", "ear", "left"), ("right", "subject-a", "ear", "right"))
        self.mark(f, "subject-a", "ear", "absent", side="left", qualifier="earring")
        self.mark(f, "subject-a", "ear", "not_observable", side="right", qualifier="earring")
        r = self.roster(keys, feature_id=f, unit="appearance", qualifier="earring")
        report = self.result(r)
        self.assertEqual(report["counts"]["absent"], 0)
        self.assertEqual(report["counts"]["not_observable"], 1)
        self.assertEqual(report["counts"]["missing_ids"], ["b"])

    def test_nonhuman_and_unspecified_stay_gaps_even_for_exclusions(self):
        r = self.roster(self.targets(target("a"), target("b")))
        first = self.judge(origin="unspecified")
        self.judge("b", "not_applicable", origin="software")
        result = m.calculate(self.c, "E", r)
        report = result["reports"]["fixed"]
        self.assertEqual(report["gaps"], {"unspecified_adjudication": 1, "nonhuman_adjudication": 1})
        self.assertEqual(report["counts"]["not_examined"], 2)
        self.assertEqual(obs.detail(self.c, "E", first)["origin"], "unspecified")
        self.assertEqual(result["inputs"][0]["recorded_status"], "present")
        self.assertEqual(result["inputs"][0]["status"], "not_examined")

    def test_d20_base_and_specific_value_keep_partial_answers_and_provenance(self):
        keys = self.targets(target("a"), target("b"))
        pin = self.judge(value="Toe opening", alternatives=["Peep aperture"], uncertainty="Unknown size")
        self.judge("b", value="Peep aperture")
        self.assertEqual(self.result(self.roster(keys))["counts"]["present"], 2)
        r = self.roster(keys, name="variant", value="Peep aperture")
        result = m.calculate(self.c, "E", r)
        count = result["reports"]["fixed"]["counts"]
        self.assertEqual((count["present"], count["unresolved"], count["maximum"]), (1, 1, 1))
        row = result["inputs"][0]
        detail = obs.detail(self.c, "E", pin)
        for key in ("revision_id", "run_id", "qualifier", "value", "alternatives", "uncertainty"):
            self.assertEqual(row[key], detail[key])
        self.assertEqual(row["review_pins"], detail["inputs"])
        self.assertEqual(row["evidence"][0]["view_id"], "v-a")

    def test_material_rollup_requires_owner_and_current_independence(self):
        f = "surfaces_leather_like"
        for part in ("body", "trim"):
            obs.add_entity(self.c, "E", "a", part, "component", "piece",
                           subject_id="subject-a", parent_id="shoe-a")
        keys = self.bind(f, ("1", "body", "whole"), ("2", "trim", "whole"))
        self.mark(f, "body", "whole", "absent")
        self.mark(f, "trim", "whole", "absent")
        components = self.roster(keys, feature_id=f, unit="component", name="parts")
        self.assertEqual(self.result(components)["counts"]["absent"], 2)
        with self.assertRaisesRegex(ValueError, "independence"):
            self.roster(keys, feature_id=f, unit="physical_item")
        pin = self.mark("garments_independence", "shoe-a", "whole", value="Independent garment")
        item = self.roster([dict(k, independence_revision=pin) for k in keys],
                           feature_id=f, unit="physical_item")
        count = self.result(item)["counts"]
        self.assertEqual((count["eligible"], count["absent"], count["unresolved"]), (1, 0, 1))
        saved = m.measure(self.c, "E", "material", roster_revision=item, **META)
        self.read(stage="adjudication", previous=pin, inputs=obs.detail(self.c, "E", pin)["inputs"],
                  feature_id="garments_independence", region="whole", side="unspecified",
                  value="Independent garment")
        self.assertFalse(self.detail(item)["current"])
        self.assertFalse(self.detail(saved)["current"])

    def test_owner_resolution_cannot_promote_unattached_region(self):
        f = "surfaces_gloss"
        self.entity("a", "patch", "region")
        keys = self.bind(f, ("1", "patch", "area"))
        with self.assertRaisesRegex(ValueError, "owner"):
            self.roster(keys, feature_id=f, unit="component")
        r = self.roster(keys, feature_id=f, unit="region")
        self.mark(f, "patch", "area")
        self.assertEqual(self.result(r)["counts"]["present"], 1)

    def test_material_by_physical_item_is_conditional_when_independence_disputed(self):
        f = "surfaces_gloss"
        obs.add_entity(self.c, "E", "a", "trim", "component", "trim",
                       subject_id="subject-a", parent_id="shoe-a")
        keys = self.bind(f, ("t", "trim", "whole", "left", "unknown"))
        self.mark(f, "trim", "whole", side="left")
        r = self.roster(keys, feature_id=f, unit="physical_item")
        reports = m.calculate(self.c, "E", r, scenarios={"separate": {"t": True},
                                                         "integrated": {"t": False}})["reports"]
        self.assertEqual(reports["separate"]["counts"]["minimum"], 1)
        self.assertIsNone(reports["integrated"]["counts"]["minimum"])

    def test_motif_and_structure_union_is_aligned_and_pinned(self):
        from runway_core.measurement.rollups import pattern_prevalence
        for label in ("marked", "plain", "hidden"):
            self.entity("a", label, "component")
        pins = []
        for question, prefix in (("surfaces_motif", "m"), ("surfaces_structural_pattern", "s")):
            keys = self.bind(question, *[(prefix + name, name, "whole")
                                         for name in ("marked", "plain", "hidden")])
            self.mark(question, "marked", "whole")
            self.mark(question, "plain", "whole", "absent")
            if prefix == "m":
                self.mark(question, "hidden", "whole", "absent")
            roster = self.roster(keys, feature_id=question, name=prefix, unit="component")
            pins.append(m.measure(self.c, "E", prefix, roster_revision=roster, **META))

        def union():
            return pattern_prevalence(self.c, "E", motif_revision=pins[0], structural_revision=pins[1])

        report = union()["reports"]["fixed"]
        count = report["inclusive"]
        self.assertEqual((count["eligible"], count["present"], count["absent"], count["unresolved"]),
                         (3, 1, 1, 1))
        self.assertEqual((count["minimum"], count["maximum"]), (1/3, 2/3))
        self.assertEqual(len(report["members"][1]["revisions"]), 2)
        self.mark("surfaces_structural_pattern", "hidden", "whole")
        with self.assertRaisesRegex(ValueError, "current"):
            union()

    def test_identity_uses_supported_hierarchy_without_inventing_subtype(self):
        f = "garments_identity"
        keys = self.bind(f, ("first", "shoe-a", "whole"), ("second", "shoe-b", "whole"))
        self.mark(f, "shoe-a", "whole", value="garment > upper-body garment > shirt")
        self.mark(f, "shoe-b", "whole", value="garment", alternatives=["shirt"])
        r = self.roster(keys, feature_id=f, value="shirt")
        count = self.result(r)["counts"]
        self.assertEqual((count["present"], count["absent"], count["unresolved"]), (1, 0, 1))
        broader = self.roster(keys, feature_id=f, value="garment", name="broad")
        self.assertEqual(self.result(broader)["counts"]["present"], 2)

    def test_qualitative_scale_and_other_load_remain_distinct(self):
        scale, load = "garments_bag_scale", "garments_bag_other_load"
        keys = self.bind(scale, ("scale", "shoe-a", "body"))
        self.mark(scale, "shoe-a", "body", value="small", uncertainty="Qualitative only")
        selected = self.roster(keys, feature_id=scale, value="small", name=scale)
        self.assertEqual(self.result(selected)["counts"]["present"], 1)
        keys = self.bind(load, ("load", "shoe-a", "body"))
        self.mark(load, "shoe-a", "body", value="direct grip, wrist")
        r = self.roster(keys, feature_id=load, name=load)
        result = self.result(r)
        self.assertIsNone(result["counts"]["minimum"])
        self.assertIn("multilabel", result["withheld_reason"])
        self.assertEqual(result["target_descriptions"], {"direct grip, wrist": 1})

    def test_hidden_and_disputed_receiving_boundaries_have_separate_denominators(self):
        f = "styling_partial_tuck"
        specs = []
        for boundary, eligibility in (("belt", "eligible"), ("band", "eligible"), ("fold", "unknown")):
            self.entity("a", boundary, "component")
            pair = obs.add_relationship(self.c, "E", "pair-" + boundary, f, ["shoe-a", boundary])
            specs.append((boundary, pair, "waist", "unspecified", eligibility))
        keys = self.bind(f, *specs)
        self.mark(f, "pair-belt", "waist", value="partial tuck")
        self.mark(f, "pair-band", "waist", "not_observable")
        r = self.roster(keys, feature_id=f, unit="pair")
        reports = m.calculate(self.c, "E", r, scenarios={"all": {"fold": True},
                                                        "confirmed": {"fold": False}})["reports"]
        all_units, confirmed = reports["all"]["counts"], reports["confirmed"]["counts"]
        self.assertEqual((all_units["eligible"], all_units["not_examined"], all_units["observable"]),
                         (3, 1, 1))
        self.assertEqual((confirmed["eligible"], confirmed["not_observable"], confirmed["resolved_share"],
                          confirmed["coverage"], confirmed["minimum"], confirmed["maximum"]),
                         (2, 1, 1, 0.5, 0.5, 1))

    def test_one_glove_and_two_sleeve_interfaces_are_two_opportunities_not_two_looks(self):
        feature = "styling_contact"
        for key in ("outer", "inner"):
            self.entity("a", key, "component")
            obs.add_relationship(self.c, "E", "contact-" + key, feature, ["shoe-a", key])
            self.mark(feature, "contact-" + key, "wrist", side="left", value="contact")
        keys = self.bind(feature, ("one", "contact-outer", "wrist", "left"),
                         ("two", "contact-inner", "wrist", "left"))
        pairs = self.roster(keys, feature_id=feature, unit="pair", name="interfaces")
        looks = self.roster(keys, feature_id=feature, unit="appearance", name="looks")
        self.assertEqual(self.result(pairs)["counts"]["present"], 2)
        report = self.result(looks)
        self.assertEqual(report["counts"]["present"], 1)
        self.assertEqual(report["counts"]["missing_ids"], ["b"])
        self.assertEqual(len(report["members"][0]["revisions"]), 2)

    def test_no_draft_descriptive_estimate_even_during_review(self):
        r = self.roster(self.targets(target("a")))
        self.read()
        roster = self.detail(r)["payload"]
        data = counts.inputs(self.c, "E", roster, "draft")
        report = counts._report(roster, data, {})
        self.assertEqual(report["members"][0]["status"], "present")
        self.assertEqual(report["counts"]["present"], 0)
        self.assertIsNone(report["counts"]["minimum"])
        with self.assertRaises(ValueError):
            counts.inputs(self.c, "E", roster, "assisted")

    def test_conflict_cannot_be_bypassed_by_appearance_rollup(self):
        f = "bag_support"
        keys = self.bind(f, ("1", "shoe-a", "body"), ("2", "shoe-a", "strap"))
        self.mark(f, "shoe-a", "body", value="Shoulder support")
        self.mark(f, "shoe-a", "strap", "absent")
        r = self.roster(keys, feature_id=f, unit="appearance")
        count = self.result(r)["counts"]
        self.assertEqual((count["present"], count["conflicting"]), (0, 1))

    def test_scope_qualifier_and_selected_variant_cannot_disagree(self):
        f = "garments_shoulder_coverage"
        keys = self.bind(f, ("1", "shoe-a", "shoulder", "left"))
        with self.assertRaises(ValueError):
            self.roster(keys, feature_id=f, qualifier="none", value="full")
        r = self.roster(keys, feature_id=f, qualifier="none")
        self.mark(f, "shoe-a", "shoulder", side="left", value="none", qualifier="none")
        count = self.result(r)["counts"]
        self.assertEqual((count["present"], count["value"]), (1, "none"))

    def test_whole_appearance_label_cannot_expand_one_sided_negative_evidence(self):
        f = "form_presence"
        obs.add_entity(self.c, "E", "a", "look-a", "appearance", "whole appearance")
        keys = self.bind(f, ("one", "look-a", "whole"))
        self.mark(f, "look-a", "whole", "absent", qualifier="skirt",
                  evidence=[dict(view_id="v-a", match_revision=1, visibility="clear",
                                 side="left", clue="One side only")])
        r = self.roster(keys, feature_id=f, unit="appearance", qualifier="skirt")
        count = self.result(r)["counts"]
        self.assertEqual((count["absent"], count["unresolved"]), (0, 2))

    def test_empty_pattern_population_never_has_an_estimate(self):
        from runway_core.measurement.rollups import pattern_prevalence
        pins = []
        for f in ("surfaces_motif", "surfaces_structural_pattern"):
            roster = self.roster(feature_id=f, name=f)
            pins.append(m.measure(self.c, "E", f, roster_revision=roster, **META))
        report = pattern_prevalence(self.c, "E", motif_revision=pins[0], structural_revision=pins[1])
        for population in ("motif", "structural", "inclusive"):
            counts = report["reports"]["fixed"][population]
            self.assertEqual(counts["eligible"], 0)
            self.assertTrue(all(counts[k] is None for k in ("minimum", "maximum", "coverage", "resolved_share")))
