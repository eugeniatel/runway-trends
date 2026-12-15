"""Synthetic grids only. All outcomes concern image measurements."""

import copy
import json
import math
import random
import unittest

from runway_core.recognition.surfaces import DEFINITIONS, analyze


RED = [187, 37, 42]
BLUE = [35, 64, 176]
DARK = [38, 38, 38]
LIGHT = [224, 224, 224]
GRAY = [125, 125, 125]


def grid(pixel=lambda x, y: GRAY, label=lambda x, y: 7, w=32, h=40):
    return dict(
        width=w, height=h, source_width=w*4, source_height=h*6,
        labels=[[label(x, y) for x in range(w)] for y in range(h)],
        rgb=[[list(pixel(x, y)) for x in range(w)] for y in range(h)],
        confidence=[[.95]*w for _ in range(h)],
    )


class FrameTests(unittest.TestCase):
    def test_contract_and_replay(self):
        frame = grid(lambda x, y: RED if y % 8 < 4 else BLUE)
        original = copy.deepcopy(frame)
        result = analyze(frame)
        self.assertEqual(frame, original)
        self.assertEqual(result, analyze(frame))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertTrue({"surface_hue_echo", "surface_light_dark", "surface_repeat"} <= set(DEFINITIONS))
        for field in ("tests", "scores", "cues"):
            self.assertEqual(set(result[field]), set(DEFINITIONS))
        for k, definition in DEFINITIONS.items():
            self.assertTrue(k.startswith("surface_") and definition and result["cues"][k])
            self.assertIn(result["tests"][k], ("1", "0", "?", "x", "u"))
            score = result["scores"][k]
            self.assertTrue(score is None or type(score) is float and 0 <= score <= 1)
        for k in result["regions"]:
            self.assertEqual(result["tests"][k], "1")

    def test_bad_frames(self):
        for wrong in (None, [], {}, 3, "grid"):
            with self.assertRaises(ValueError):
                analyze(wrong)
        for field in grid(w=1, h=1):
            f = grid(w=1, h=1)
            del f[field]
            with self.subTest(field=field), self.assertRaises(ValueError):
                analyze(f)
        for field, value in (
            ("width", True), ("height", 0), ("source_width", -4), ("source_height", 3.5),
            ("rgb", []), ("labels", [[6, 6]]), ("confidence", [None]),
        ):
            f = grid(w=1, h=1)
            f[field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                analyze(f)

    def test_bad_values_even_off_clothing(self):
        for field, values in (
            ("labels", (-1, 18, True, 4., None)),
            ("confidence", (-.01, 1.01, math.nan, math.inf, False, "1")),
            ("rgb", (None, [1], [1, 2, 3, 4], [0, 1., 0], [2, False, 3], [0, 0, 256], [-1, 2, 3])),
        ):
            for v in values:
                f = grid(label=lambda x, y: 0, w=1, h=1)
                f[field][0][0] = v
                with self.subTest(field=field, value=v), self.assertRaises(ValueError):
                    analyze(f)

    def test_insufficient_opportunity(self):
        low = grid()
        low["confidence"] = [[.59]*32]*40
        upsampled = grid()
        upsampled["source_width"] = 8
        for f in (low, upsampled, grid(w=5, h=6), grid(label=lambda x, y: 0)):
            result = analyze(f)
            self.assertEqual(set(result["tests"].values()), {"x"})
            self.assertEqual(set(result["scores"].values()), {None})

    def test_mostly_uncertain_mask_does_not_give_negatives(self):
        f = grid()
        f["confidence"][:25] = [[.1]*32]*25
        self.assertNotIn("0", analyze(f)["tests"].values())

    def test_only_reliable_clothing_interiors(self):
        others = [i for i in range(18) if i not in (4, 5, 6, 7)]
        label = lambda x, y: 4 if 6 <= x < 26 and 6 <= y < 34 else others[(x+y) % len(others)]
        base = grid(label=label)
        changed = grid(lambda x, y: GRAY if label(x, y) == 4 else
                       (RED if (x//2 + y//2) % 2 else LIGHT), label)
        self.assertEqual(analyze(base), analyze(changed))
        self.assertEqual(analyze(changed)["diagnostics"]["interior_cells"], 18*26)
        changed["rgb"][6] = [LIGHT]*32
        self.assertEqual(set(analyze(changed)["tests"].values()), {"0"})


class ColorTests(unittest.TestCase):
    def test_uniform_chromatic_field_across_label_seam(self):
        f = grid(lambda x, y: RED, lambda x, y: 4 if y < 20 else 5)
        result = analyze(f)
        self.assertEqual(result["tests"]["surface_hue_echo"], "0")
        self.assertEqual(result["diagnostics"]["surface_hue_echo"]["strong_patches"], 1)
        self.assertEqual([r["class"] for r in result["diagnostics"]["by_class"]], ["upper", "skirt"])

    def test_one_cell_bridge_is_still_continuous(self):
        f = grid(lambda x, y: RED if y < 10 or y >= 30 or x == 5 else GRAY)
        self.assertEqual(analyze(f)["tests"]["surface_hue_echo"], "0")

    def test_hue_wrap_and_bright_chromatic_regions(self):
        for first, second in (([200, 30, 100], [200, 30, 110]), ([255, 255, 0], [250, 240, 0])):
            f = grid(lambda x, y: first if x < 10 else second if x > 20 else GRAY)
            result = analyze(f)
            self.assertEqual(result["tests"]["surface_hue_echo"], "1")
            self.assertLess(result["diagnostics"]["surface_hue_echo"]["separation_deg"], 10)

    def test_gradual_fold_or_one_cell_division(self):
        shaded = grid(lambda x, y: [round(v*(.5+.5*math.sin(2*math.pi*x/24))) for v in RED])
        cut = grid(lambda x, y: RED if x != 12 else GRAY)
        for f in (shaded, cut):
            self.assertEqual(analyze(f)["tests"]["surface_hue_echo"], "?")

    def test_hue_pair_and_coordinates(self):
        f = grid(lambda x, y: RED if y < 10 else [205, 54, 67] if y >= 30 else GRAY)
        result = analyze(f)
        self.assertEqual(result["tests"]["surface_hue_echo"], "1")
        info = result["diagnostics"]["surface_hue_echo"]
        self.assertLess(info["separation_deg"], 10)
        self.assertEqual([p["box"] for p in info["pair"]], [[1, 1, 30, 9], [1, 30, 30, 38]])

    def test_occluder_is_not_a_color_interruption(self):
        color = lambda x, y: BLUE if y not in range(18, 22) else RED
        for label in (0, 8, 16, 17):
            f = grid(color, lambda x, y: 7 if y not in range(18, 22) else label)
            self.assertEqual(analyze(f)["tests"]["surface_hue_echo"], "?")
        separated = grid(color, lambda x, y: 4 if y < 18 else 6 if y >= 22 else 8)
        self.assertEqual(analyze(separated)["tests"]["surface_hue_echo"], "1")

    def test_different_hues_and_neutrals(self):
        for first, second in ((BLUE, RED), (DARK, LIGHT), (GRAY, [121, 121, 124])):
            f = grid(lambda x, y: first if y < 10 else second if y >= 30 else GRAY)
            self.assertEqual(analyze(f)["tests"]["surface_hue_echo"], "0")

    def test_large_contrast_and_gradient(self):
        for label in (lambda x, y: 7, lambda x, y: 4 if y < 20 else 6):
            result = analyze(grid(lambda x, y: LIGHT if y < 20 else DARK, label))
            self.assertEqual(result["tests"]["surface_light_dark"], "1")
            self.assertGreater(result["diagnostics"]["surface_light_dark"]["delta_L"], .5)
        ramp = grid(lambda x, y: [round(x*255/31)]*3)
        self.assertEqual(analyze(ramp)["tests"]["surface_light_dark"], "?")
        trim = grid(lambda x, y: LIGHT if x in (12, 13) else DARK)
        self.assertEqual(analyze(trim)["tests"]["surface_light_dark"], "0")

    def test_narrow_strip_has_no_opportunity_for_thick_patches(self):
        f = grid(lambda x, y: LIGHT if y < 20 else DARK, w=4)
        self.assertEqual(analyze(f)["tests"]["surface_light_dark"], "x")


class SpatialTests(unittest.TestCase):
    def test_two_axes_and_different_periods(self):
        for axis, period in (("horizontal", 6), ("vertical", 8)):
            result = analyze(grid(lambda x, y: BLUE if
                                  (x if axis == "horizontal" else y) % period < period//2 else RED))
            self.assertEqual(result["tests"]["surface_repeat"], "1")
            info = result["diagnostics"]["surface_repeat"]
            self.assertEqual((info["axis"], info["lag"]), (axis, period))
            self.assertEqual(info["first_residual"], 0.)
            self.assertEqual(result["tests"]["surface_fine_texture"], "0")
            self.assertEqual(result["tests"]["surface_spots"], "0")

    def test_returns_cannot_cross_gaps(self):
        pixel = lambda x, y: LIGHT if x % 6 < 3 else DARK
        f = grid(pixel, lambda x, y: 0 if x in (10, 22) else 4)
        self.assertEqual(analyze(f)["tests"]["surface_repeat"], "0")
        f = grid(lambda x, y: LIGHT if x in (5, 6, 11, 12) else DARK)
        self.assertNotEqual(analyze(f)["tests"]["surface_repeat"], "1")

    def test_grid_scale_and_sparse_bright_cells(self):
        checker = grid(lambda x, y: LIGHT if (x//2+y//2) % 2 else DARK)
        result = analyze(checker)
        self.assertEqual(result["tests"]["surface_fine_texture"], "1")
        self.assertNotEqual(result["tests"]["surface_spots"], "1")
        self.assertEqual(result["diagnostics"]["surface_repeat"]["lag"], 4)
        tiny = grid(lambda x, y: LIGHT if (x+y) % 2 else DARK)
        for key in ("surface_fine_texture", "surface_repeat", "surface_spots"):
            self.assertEqual(analyze(tiny)["tests"][key], "?")
        for side in (1, 2):
            f = grid(lambda x, y: LIGHT if x % 8 < side and y % 8 < side else DARK)
            self.assertEqual(analyze(f)["tests"]["surface_spots"], "1" if side == 2 else "0")

    def test_independent_random_pixels_do_not_form_a_repeat(self):
        rng = random.Random(103)
        f = grid(lambda x, y: [rng.randint(25, 220)]*3, w=100, h=100)
        self.assertNotEqual(analyze(f)["tests"]["surface_repeat"], "1")

    def test_distant_strips_cannot_be_pooled(self):
        def pixel(x, y):
            if y % 27 >= 3:
                return GRAY
            return DARK if x % 4 < 2 else LIGHT

        f = grid(pixel, w=32, h=100)
        self.assertNotEqual(analyze(f)["tests"]["surface_repeat"], "1")

    def test_small_mask_can_support_color_but_no_spatial_decision(self):
        result = analyze(grid(lambda x, y: LIGHT if y >= 5 else DARK, w=10, h=10))
        self.assertEqual(result["tests"]["surface_light_dark"], "1")
        for key in ("surface_fine_texture", "surface_repeat", "surface_spots"):
            self.assertEqual(result["tests"][key], "x")
