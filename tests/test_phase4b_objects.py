"""Check the decision boundaries separately from Phase 3 persistence."""

import unittest

from runway_core import garments as g


def inspect(key, **cues):
    return g.assess(key, dict(visibility="clear", **cues))


class ObjectTests(unittest.TestCase):
    def test_one_piece_matrix_keeps_unknown_axes(self):
        connected = dict(visibility="clear", waist="continuous", both_sections_traced=True)
        separate = dict(connected, waist="separate", junction_checked=True)
        divided = dict(visibility="clear", opening="two", separate_hems=True, inner_paths=True)
        undivided = dict(visibility="clear", opening="one", perimeter_traced=True,
                         hidden_layer_excluded=True)
        for waist in (connected, separate, {}):
            for lower in (divided, undivided, {}):
                options = g.garment_structure(waist, lower)
                self.assertEqual(len(options["candidates"]), (1 if waist else 2) * (1 if lower else 2))
        result = g.garment_structure(dict(visibility="occluded"), divided)
        self.assertEqual(result["waist"]["status"], "not_observable")
        self.assertEqual(result["candidates"], ["divided one-piece garment",
                                               "separate upper and divided lower section"])
        self.assertEqual(g.garment_structure({"inapplicable": "No torso section"}, {})["candidates"], [])

    def test_all_form_routes_and_missing_discriminators(self):
        # Exercise the published cue guide, including each single missing
        # discriminator. These are contract checks, not validation data.
        for form, spec in g.question("form_presence")["forms"].items():
            with self.subTest(form=form):
                seen = spec["observed"]
                self.assertEqual(inspect("form_presence", form=form, observed=seen)["value"], form)
                for cue in seen:
                    result = inspect("form_presence", form=form, observed=[c for c in seen if c != cue])
                    self.assertEqual(result["status"], "indeterminate")
                    self.assertIn(cue.replace("_", " "), result["missing"])

    def test_every_qualified_attribute_route_is_executable(self):
        for key in g.FEATURES:
            for target, observed in g.question(key).get("targets", {}).items():
                with self.subTest(key=key, target=target):
                    answer = inspect(key, target=target, observed=observed)
                    self.assertEqual(answer["value"], target)
                    for cue in observed:
                        subset = [c for c in observed if c != cue]
                        self.assertEqual(inspect(key, target=target, observed=subset)["status"], "indeterminate")

    def test_parent_survives_unknown_child_and_reference_only(self):
        data = dict(form="Western shirt", observed=["upper_body", "finished_opening", "collar",
                    "finished_sleeves", "snaps", "single_button"])
        self.assertEqual(inspect("form_presence", **data)["status"], "indeterminate")
        self.assertEqual(inspect("garments_identity", **data)["status"], "indeterminate")
        answer = inspect("garments_identity", **data, whole_object_traced=True)
        self.assertEqual(answer["value"], "garment > upper-body garment > shirt or blouse")
        self.assertIn("Western shirt", answer["alternatives"])
        self.assertIn("pointed yoke", answer["missing"])
        data["observed"] = ["opposing_fronts", "placket", "collar", "separate_cuffs"]
        self.assertEqual(inspect("garments_identity", **data, whole_object_traced=True)["value"],
                         "garment > upper-body garment > shirt")
        data["observed"] = ["shirt_body", "pointed_yoke", "shaped_chest_pockets", "snaps"]
        self.assertEqual(inspect("garments_identity", **data, whole_object_traced=True)["value"],
                         "garment > upper-body garment > shirt > Western shirt")
        data = dict(form="Mary Jane", observed=["shoe_body", "instep_bridge"])
        self.assertEqual(inspect("form_presence", **data)["value"], "Mary Jane")
        self.assertEqual(inspect("garments_identity", **data, whole_object_traced=True)["status"],
                         "indeterminate")

    def test_tee_labels_and_upper_detail_are_independent(self):
        shared = ["tee_body", "contrasting_neck_band", "contrasting_sleeve_bands",
                  "close_fit", "visible_short_hem", "applied_imagery"]
        for name in ("baby tee", "ringer tee", "graphic tee"):
            self.assertEqual(inspect("form_presence", form=name, observed=shared)["value"], name)
        self.assertEqual(inspect("form_presence", form="sweater", observed=["ribbing"])["status"],
                         "indeterminate")
        self.assertEqual(inspect("garments_upper_detail", target="ribbing",
                                 observed=["repeated_ridges"])["status"], "present")
        self.assertEqual(inspect("garments_upper_detail", target="apparent V",
                                 observed=["converging_edges", "V_base", "skin_tone"])["value"], "apparent V")
        self.assertEqual(inspect("garments_upper_support", target="neck",
                                 observed=["high_neck", "bare_shoulder"])["status"], "indeterminate")
        for form, observed in (("hoodie", ["hood"]), ("one-shoulder", ["single_shoulder_support"]),
                               ("tailored jacket", ["single_lapel"]), ("bomber", ["gathered_hem"]),
                               ("bodysuit", ["tucked_top"]), ("watch", ["watch_links", "rectangular_face"]),
                               ("boot-sandal", ["securing_bands", "open_toes"])):
            self.assertEqual(inspect("form_presence", form=form, observed=observed)["status"], "indeterminate")

    def test_source_scope_and_explicit_exclusions(self):
        claim = dict(basis="claim", form="dress", assertion="names", exact_match=True)
        self.assertEqual(inspect("form_presence", source_scope="collection", **claim)["status"], "indeterminate")
        self.assertEqual(inspect("form_presence", source_scope="entity", **claim)["value"], "dress")
        claim["assertion"] = "silent"
        self.assertEqual(inspect("form_presence", source_scope="entity", **claim)["status"], "indeterminate")
        claim["assertion"] = "excludes"
        self.assertEqual(inspect("form_presence", source_scope="entity", **claim)["status"], "absent")
        for data in (dict(form="dress", assertion="names"), dict(claim, observed=["dress_body"])):
            with self.assertRaises(ValueError):
                inspect("form_presence", **data)
        self.assertEqual(inspect("form_presence", form="belt", all_regions_inspected=True)["status"],
                         "indeterminate")
        self.assertEqual(inspect("form_presence", form="belt", all_regions_inspected=True,
                         exclusion="Waist clear around full perimeter")["status"], "absent")
        for subject in ("function", "source garment", "set membership", "model"):
            result = inspect("garments_attribution", subject=subject, exact_match=True,
                             statement="Other design", source_scope="line")
            self.assertEqual(result["status"], "indeterminate")

    def test_division_continuity_and_wrap(self):
        self.assertEqual(inspect("garments_leg_division", center_fold=True)["status"], "indeterminate")
        self.assertEqual(inspect("garments_leg_division", opening="two", separate_hems=True,
                                 inner_paths=True)["status"], "present")
        self.assertEqual(inspect("garments_leg_division", opening="one", perimeter_traced=True)["status"],
                         "indeterminate")
        self.assertEqual(inspect("garments_leg_division", opening="one", perimeter_traced=True,
                                 hidden_layer_excluded=True)["status"], "absent")
        self.assertEqual(inspect("garments_waist_continuity", waist="hidden",
                                 shared_pattern=True)["status"], "indeterminate")
        self.assertEqual(inspect("garments_waist_continuity", waist="permanent_join",
                                 both_sections_traced=True)["status"], "present")
        self.assertEqual(inspect("garments_waist_continuity", waist="separate",
                                 both_sections_traced=True, junction_checked=True)["status"], "absent")
        for target in ("wrap", "fixed overlap", "working tie"):
            self.assertEqual(inspect("garments_skirt_detail", target=target,
                                     observed=["knot", "superimposed_panel_edges"])["status"], "indeterminate")

    def test_removability_and_assembly_do_not_add_objects(self):
        self.assertEqual(inspect("garments_removability", target="releasable",
                                 observed=["full_connection_traced", "release_demonstrated"])["status"], "present")
        self.assertEqual(inspect("garments_independence", junction="releasable",
                                 moves_separately=True, kind="accessory")["status"], "indeterminate")
        self.assertEqual(inspect("garments_independence", junction="fixed",
                                 entire_boundary=True)["status"], "absent")
        self.assertEqual(inspect("garments_assembly", target="connected",
                                 observed=["shared_grip", "distinct_bodies"])["status"], "indeterminate")
        body = dict(kind="container", shared_grip=True, usable_body=True, separate_mouth=True)
        self.assertEqual(inspect("garments_independence", **body)["status"], "indeterminate")
        self.assertEqual(inspect("garments_independence", **body, independent_use=True)["status"], "present")
        del body["separate_mouth"]
        self.assertEqual(inspect("garments_independence", **body, independent_use=True)["status"], "indeterminate")

    def test_object_transformations_require_reference_and_operation_evidence(self):
        common = dict(reference="case", component="wall", location="side", retained="lock",
                      change="planes collapse", result="folding case")
        for key in ("garments_transformation", "garments_reported_transformation"):
            for kind, observed in g.question(key)["operations"].items():
                with self.subTest(operation=kind):
                    cues = dict(common, operation=kind, observed=observed)
                    if key == "garments_reported_transformation":
                        self.assertEqual(inspect(key, **cues)["status"], "indeterminate")
                        cues.update(exact_match=True, source_scope="entity")
                    self.assertEqual(inspect(key, **cues)["value"], kind)
                    for field in common:
                        subset = {k: v for k, v in cues.items() if k != field}
                        self.assertEqual(inspect(key, **subset)["status"], "indeterminate")
                    self.assertEqual(inspect(key, **dict(cues, observed=observed[:-1]))["status"], "indeterminate")
        for operation, clue in (("reconstruction", "patchwork"), ("reduction", "hidden_edge"),
                                ("modularity", "zip"), ("structural softening", "fold"),
                                ("displacement", "styling_change")):
            self.assertEqual(inspect("garments_transformation", **common, operation=operation,
                                     observed=[clue])["status"], "indeterminate")
        with self.assertRaises(ValueError):
            inspect("garments_transformation", **common, operation="material imitation")
        with self.assertRaises(ValueError):
            inspect("garments_reported_transformation", **common, basis="visual",
                    operation="material imitation")

    def test_relative_scale_and_attributed_dimensions(self):
        scale = dict(comparison="hand-scale", reference="hand", edges_visible=True, similar_plane=True)
        self.assertEqual(inspect("garments_bag_scale", **scale)["status"], "indeterminate")
        measured = inspect("garments_bag_scale", **scale, distortion_excluded=True)
        self.assertEqual(measured["value"], "mini")
        self.assertIn("uncalibrated", measured["uncertainty"])
        actual = dict(stated_measure="12.5", units="cm", dimension="width", variant_matched=True)
        self.assertEqual(inspect("garments_bag_dimension", source_scope="line", **actual)["status"],
                         "indeterminate")
        self.assertEqual(inspect("garments_bag_dimension", source_scope="entity", **actual)["value"],
                         "width 12.5 cm")
        for invalid in ("", "medium", "-10", "0", "Infinity", "NaN"):
            with self.assertRaises(ValueError):
                inspect("garments_bag_dimension", stated_measure=invalid)

    def test_pair_completeness_and_trait_symmetry(self):
        visible = inspect("garments_side_presence", bounded_object=True, located_on_side=True)
        hidden = g.assess("garments_side_presence", {"visibility": "occluded"})
        bare = inspect("garments_side_presence", bare=True, whole_region_checked=True)
        left = g.compare_sides({"left": visible}, orientation="image")
        self.assertIsNone(left["sides"]["right"])
        self.assertEqual(left["pattern"], "unresolved")
        for right, pattern in ((bare, "one-sided"), (hidden, "unresolved"), (visible, "both visible")):
            pair = g.compare_sides(dict(left=visible, right=right), orientation="wearer")
            self.assertEqual(pair["pattern"], pattern)
            self.assertIsNone(pair["attribute_match"])
        for comparable, expected in ((False, None), (True, False)):
            pair = g.compare_sides(dict(left=visible, right=visible), orientation="wearer",
                                   comparable=comparable, attribute=dict(left="hoop", right="drop"))
            self.assertIs(pair["attribute_match"], expected)
        with self.assertRaises(ValueError):
            g.compare_sides(dict(left=visible, right=hidden), orientation="wearer",
                            comparable=True, attribute=dict(left="hoop", right="hoop"))
