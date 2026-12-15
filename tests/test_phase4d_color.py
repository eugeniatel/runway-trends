"""D97–114 calculations on fabricated RGB triplets and masks."""

import json
import math
import unittest

from runway_core import surfaces as s


SOURCE = dict(event_id="E", appearance_id="a", view_id="frame", state_id="front",
              match_revision=1, profile="sRGB", projection="front", illumination="light 1",
              processing="none", setup="camera 1")


def sample(colors, **options):
    full, empty = [[1]*len(colors)], [[0]*len(colors)]
    args = dict(source=SOURCE, region_id="r", reflections=empty, shadows=empty, mixed=empty,
                stable=full, hue_supported=True)
    return s.sample_region([colors], full, **{**args, **options})


class ColorTests(unittest.TestCase):
    def test_oklab_reference_endpoints_and_red(self):
        self.assertEqual(s.oklab([0]*3), [0., 0., 0.])
        self.assertEqual(s.oklab([255]*3), [1., 0., 0.])
        for x, y in zip(s.oklab([255, 0, 0]), (.62795536, .22486306, .1258463)):
            self.assertAlmostEqual(x, y, places=7)
        self.assertEqual(s.hue_distance(359, 1), 2)
        self.assertIsNone(s.hue_distance(90, None))
        self.assertIsNone(sample([[42]*3])["summaries"]["observed"]["oklch"][2])
        for rgb in [[-1, 0, 0], [True, 1, 1], [256]*3, [22, 10], [math.nan]*3]:
            with self.assertRaises(ValueError):
                s.oklab(rgb)

    def test_preserve_highlights_clipping_mixed_and_shadows(self):
        colors = [[255, 205, 180], [211, 125, 90], [221, 215, 210], [45, 10, 7], [20, 0, 30]]
        result = sample(colors, reflections=[[1, 0, 0, 0, 0]], shadows=[[0, 0, 0, 1, 0]],
                        mixed=[[0, 0, 1, 0, 0]])
        self.assertEqual(result["possible_clipping"], 2)
        self.assertEqual(result["endpoints"], {"0": [0, 1, 0], "255": [1, 0, 0]})
        self.assertEqual(result["summaries"]["observed"]["pixels"], 5)
        self.assertEqual(result["summaries"]["candidate"]["median_rgb"], colors[1])
        self.assertEqual(result["samples"][0]["flags"], ["reflections", "stable"])
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertIsNone(result["summaries"]["observed"]["oklch"][2])
        self.assertIsNotNone(result["summaries"]["candidate"]["oklch"][2])

    def test_reflection_only_does_not_supply_stable_color(self):
        glint = sample([[233, 212, 209]], reflections=[[1]])
        field = sample([[35, 67, 110]])
        self.assertIsNone(glint["summaries"]["candidate"])
        self.assertIsNone(s.contrast(glint, field, comparable=True)["difference"])
        seen = s.contrast(glint, field, mode="observed", comparable=True)["difference"]
        self.assertLess(seen["delta_lightness"], 0)
        self.assertGreater(seen["distance_ok"], 0)

    def test_unobserved_median_and_unstable_hue(self):
        colors = [[200, 20, 40], [30, 190, 80], [140, 90, 150]]
        measured = sample(colors, hue_supported=False)
        obs = measured["summaries"]["observed"]
        self.assertNotIn(obs["median_rgb"], colors)
        self.assertIn(obs["nearest_observed"], colors)
        contrast = s.contrast(measured, sample([[210, 20, 30]]), comparable=True)["difference"]
        self.assertIsNone(contrast["hue_degrees"])
        self.assertIsNone(contrast["opposition_error"])

    def test_view_and_color_management_limits(self):
        colors = [[140, 40, 30]]
        first = sample(colors)
        for key, value in [("profile", "unknown"), ("profile", "assumed_sRGB"),
                           ("illumination", "light 2"), ("setup", "unknown"), ("processing", "grade"),
                           ("projection", "rear")]:
            second = sample(colors, source={**SOURCE, key: value, "view_id": "other"})
            result = s.contrast(first, second, comparable=True)
            self.assertTrue(result["limits"])
            self.assertIsNone(result["difference"])
        self.assertIsNone(s.contrast(first, first, comparable=False)["difference"])
        unknown = sample(colors, source=dict(SOURCE, profile="unknown"))
        self.assertNotIn("oklab", unknown["summaries"]["observed"])
        with self.assertRaises(ValueError):
            s.contrast(first, sample(colors, source=dict(SOURCE, match_revision=2)), comparable=True)
        with self.assertRaises(ValueError):
            sample(colors, source=dict(SOURCE, profile="unmarked_video"))
        with self.assertRaises(ValueError):
            sample([[0, 1, 2.5]])

    def test_interior_boundary_bands(self):
        left = [[1, 1, 1, 0, 0, 0]]*2
        right = [[0, 0, 0, 1, 1, 1]]*2
        result = s.boundary_bands(left, right, width=1)
        self.assertEqual(result["shared_edges"], 2)
        self.assertEqual(result["first"], [[0, 1, 0, 0, 0, 0]]*2)
        self.assertEqual(result["second"], [[0, 0, 0, 0, 1, 0]]*2)
        wide = s.boundary_bands(left, right, width=2)
        self.assertEqual(wide["first"][0], [1, 1, 0, 0, 0, 0])
        with self.assertRaises(ValueError):
            s.boundary_bands(left, left, width=1)

    def test_exact_change_decomposition(self):
        options = dict(tracked=True, comparable=True)
        result = s.chroma_change(2, .1, 4, .3, **options)
        self.assertAlmostEqual(result["area_effect"], .4)
        self.assertAlmostEqual(result["mean_effect"], .6)
        self.assertAlmostEqual(result["total"], 1)
        self.assertIsNone(s.chroma_change(0, None, 4, .3, **options))
        self.assertIsNone(s.chroma_change(1, .1, 4, .3, comparable=False, tracked=True))


class PaletteTests(unittest.TestCase):
    def palette(self, colors, **options):
        data = dict(clothing=[[1]*4+[0, 0, 0]], fashion=[[1]*5+[0, 0]], styled=[[1]*6+[0]],
                    colors=colors, unresolved=[[0]*7], narrow=["white"], extended=["white", "navy"])
        return s.nested_palettes(**{**data, **options})

    def test_visible_nesting_ties_and_neutral_conventions(self):
        masks = dict(white=[[1, 1, 0, 0, 0, 0, 0]], navy=[[0, 0, 1, 1, 0, 0, 0]],
                     crimson=[[0, 0, 0, 0, 1, 0, 1]], tan=[[0, 0, 0, 0, 0, 1, 0]])
        result = self.palette(masks)
        clothing = result["clothing"]
        self.assertEqual(clothing["rank"], "tie")
        self.assertEqual(clothing["leaders"], ["navy", "white"])
        self.assertEqual(clothing["narrow"]["lower"], .5)
        self.assertEqual(clothing["extended"]["lower"], 1)
        self.assertEqual(clothing["resolved_diversity"]["inverse_simpson"], 2)
        self.assertEqual(result["accessory_roles"], {"crimson": "introduced"})
        self.assertEqual(result["styled"]["total"], 6)
        self.assertEqual(result["styled"]["coverage"]["crimson"]["confirmed"], 1)
        with self.assertRaises(ValueError):
            self.palette(masks, extended=["navy"])
        with self.assertRaises(ValueError):
            self.palette(masks, fashion=[[0]*7])

    def test_overlap_unassigned_and_uncertain_rank(self):
        masks = dict(white=[[1, 1, 1, 0, 0, 0, 0]], navy=[[0, 1, 0, 0, 1, 0, 0]])
        result = self.palette(masks)
        self.assertEqual(result["clothing"]["rank"], "unresolved")
        self.assertEqual(result["clothing"]["conflicts"], 1)
        self.assertEqual(result["clothing"]["unresolved"], 2)
        self.assertEqual(result["clothing"]["coverage"]["white"]["lower"], .5)
        self.assertEqual(result["accessory_roles"]["navy"], "unresolved")
        self.assertEqual(result["clothing"]["resolved_diversity"]["richness"], 1)
        self.assertEqual(self.palette({})["styled"]["rank"], "unresolved")
        masks["navy"] = [[0, 0, 0, 0, 0, 0, 0]]
        self.assertEqual(self.palette(masks)["clothing"]["leaders"], ["white"])

    def test_area_weighted_means_and_observed_medoids(self):
        a, b = [14, 22, 42], [205, 102, 10]
        measured = sample([a]*3+[b])
        one = s.clusters(measured, k=1)
        self.assertEqual(one["clusters"][0]["representative"], a)
        mean = s.clusters(measured, k=1, mode="mean")["clusters"][0]["center"]
        for value, x, y in zip(mean, s.oklab(a), s.oklab(b)):
            self.assertAlmostEqual(value, (3*x+y)/4)
        many = s.clusters(measured, k=5)
        self.assertEqual(len(many["clusters"]), 2)
        self.assertEqual(many, s.clusters(measured, k=5))

    def test_transport_distribution_and_placement(self):
        red, gray = [210, 30, 20], [127]*3

        def named(n, location):
            return dict(gray=dict(rgb=gray, pixels=100-n, locations=["garment"]),
                        red=dict(rgb=red, pixels=n, locations=[location]))

        a, b, c = named(5, "waist"), named(95, "waist"), named(5, "cuff")
        ab = s.compare_palettes(a, b, comparable=True)
        ac = s.compare_palettes(a, c, comparable=True)
        self.assertEqual(ab["membership"], 1)
        self.assertAlmostEqual(ab["area_distance"], .9)
        self.assertAlmostEqual(ab["transport_ok"], .9*math.dist(s.oklab(red), s.oklab(gray)))
        self.assertEqual(ac["transport_ok"], 0)
        self.assertNotEqual(ac["spatial"], 1)
        self.assertIsNone(s.compare_palettes(a, c, comparable=False)["transport_ok"])
