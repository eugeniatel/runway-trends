"""Offline geometry checks. All shapes and parsing probabilities are synthetic."""

from copy import deepcopy
import json
import unittest

from runway_core.recognition.geometry import DEFINITIONS, analyze


SPREAD, NARROW = "geo_lower_spread", "geo_waist_narrow"
SHAPE = (10, 12, 10, 7, 10, 12, 13, 16, 17, 20)


def frame(radii=SHAPE, label=7, width=64, rows=6):
    height = 10 * rows + 4
    labels = [[0] * width for _ in range(height)]
    for i, radius in enumerate(radii):
        for y in range(2 + i * rows, 2 + (i + 1) * rows):
            center = width // 2
            labels[y][center-radius:center+radius] = [label] * (radius * 2)
    return dict(width=width, height=height, source_width=width * 2,
                source_height=height * 5, labels=labels,
                confidence=[[0.9] * width for _ in range(height)],
                rgb=[[[0, 100, 255] for _ in range(width)] for _ in range(height)])


class OutlineTests(unittest.TestCase):
    def test_json_contract_repeatability_and_no_input_changes(self):
        f = frame()
        saved = deepcopy(f)
        result = analyze(f)
        self.assertEqual(saved, f)
        self.assertEqual(analyze(f), result)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
        self.assertTrue({SPREAD, NARROW} <= set(DEFINITIONS))
        for field in ("tests", "cues", "scores"):
            self.assertEqual(set(result[field]), set(DEFINITIONS))
        for key, definition in DEFINITIONS.items():
            self.assertTrue(key.startswith("geo_") and definition and result["cues"][key])
            self.assertTrue(0.0 <= result["scores"][key] <= 1.0)
        self.assertTrue(all(result["tests"][k] == "1" for k in result["regions"]))

    def test_bilateral_spread_and_narrowing_have_distinct_references(self):
        out = analyze(frame((10, 14, 10, 7, 10, 12, 13, 16, 17, 20)))
        self.assertEqual(out["tests"], {SPREAD: "1", NARROW: "1"})
        narrow = out["measurements"][NARROW]
        self.assertEqual(narrow["narrow_deciles"], [3])
        self.assertEqual(narrow["wide_deciles"], [1, 5])
        upper, lower = narrow["comparisons"]
        self.assertAlmostEqual(upper["span_change"], 1 - 7 / 14)
        self.assertAlmostEqual(lower["span_change"], 1 - 7 / 12)
        self.assertEqual(lower["left_out_px"], 10)
        self.assertEqual(lower["right_out_px"], 10)
        a, b = out["measurements"][SPREAD]["comparisons"]
        self.assertAlmostEqual(a["occupied_change"], 16 / 12 - 1)
        self.assertAlmostEqual(b["occupied_change"], 17 / 12 - 1)

    def test_nonsquare_axes_area_and_slope_are_in_source_coordinates(self):
        f = frame(width=72)
        p = analyze(f)["profile"]
        self.assertEqual(p["grid"], [72, 64])
        self.assertEqual(p["cell_px"], [2, 5])
        self.assertEqual(p["extent_y"], [2, 62])
        self.assertEqual(p["widest_rows"], list(range(56, 62)))
        self.assertEqual(p["drop_px"], 300)
        self.assertEqual(p["mask_area_px2"], 2 * sum(SHAPE) * 6 * 2 * 5)
        self.assertEqual(p["lower_half_area_share"], sum(SHAPE[5:]) / sum(SHAPE))
        self.assertAlmostEqual(p["span_change_per_y"][0], (48 - 40) / 30)
        self.assertAlmostEqual(p["span_to_drop"][0], 40 / 300)
        f["source_width"] *= 3
        f["source_height"] *= 3
        q = analyze(f)["profile"]
        self.assertEqual(q["mask_area_px2"], 9 * p["mask_area_px2"])
        self.assertEqual(q["span_to_drop"], p["span_to_drop"])
        self.assertEqual(q["span_change_per_y"], p["span_change_per_y"])

    def test_runs_preserve_class_changes_and_exclude_accessories_and_body(self):
        f = frame([0] * 10)
        f["labels"][10][1:19] = [1, 2, 3, 4, 4, 7, 8, 5, 6, 6, 9, 10, 11, 12, 13, 14, 15, 16]
        f["labels"][10][19] = 17
        p = analyze(f)["profile"]
        self.assertEqual(len(p["rows"]), 1)
        row = p["rows"][0]
        self.assertEqual(row["runs"], [[4, 6, 4], [6, 7, 7], [8, 9, 5], [9, 11, 6]])
        self.assertEqual(row["occupied"], 6)
        self.assertEqual(row["span"], 7)
        self.assertEqual(row["gap_labels"], [8])
        self.assertEqual(p["mask_area_px2"], 60)

    def test_inclusive_boundary_survives_nonintegral_resize(self):
        # 19 to 25 cells. The adverse placement gives (24 - 20) / 20.
        f = frame([9] * 6 + [12] * 4, width=61)
        for row in f["labels"][2:62]:
            row[row.index(7) - 1] = 7
        for factor in (1, 3, 7, 10, 27):
            f["source_width"] = 109 * factor
            f["source_height"] = 200 * factor
            out = analyze(f)
            self.assertEqual(out["tests"][SPREAD], "1")
            self.assertAlmostEqual(out["measurements"][SPREAD]["comparisons"][0]["joint_range"][0], 0.2)

    def test_absence_requires_observable_areas(self):
        out = analyze(frame([12] * 10))
        self.assertEqual(out["tests"], {NARROW: "0", SPREAD: "0"})
        self.assertEqual(out["measurements"][NARROW]["narrow_deciles"], [2, 3, 4])
        self.assertEqual(out["scores"][NARROW], 0.0)
        self.assertEqual(out["regions"], {})
        f = frame([12] * 10)
        f["labels"][20] = [0] * 64
        out = analyze(f)
        self.assertEqual(out["tests"], {NARROW: "?", SPREAD: "0"})
        self.assertIn("missing rows", out["profile"]["bands"][3]["issues"])

    def test_one_way_taper_does_not_have_two_wider_references(self):
        out = analyze(frame(range(20, 10, -1)))
        self.assertEqual(out["tests"][NARROW], "0")
        self.assertLess(out["measurements"][NARROW]["comparisons"][1]["span_change"], 0)

    def test_lower_only_has_no_supported_waist_anchor(self):
        out = analyze(frame(label=5))
        self.assertEqual(out["tests"], {NARROW: "x", SPREAD: "1"})
        self.assertIsNone(out["scores"][NARROW])
        self.assertEqual(analyze(frame(label=4))["tests"], {NARROW: "x", SPREAD: "x"})

    def test_displaced_projection_does_not_establish_bilateral_spread(self):
        f = frame()
        for y in range(44, 56):
            line = f["labels"][y]
            f["labels"][y] = [0] * 7 + line[:-7]
        out = analyze(f)
        self.assertEqual(out["tests"][SPREAD], "?")
        self.assertIn("Bilateral", out["cues"][SPREAD])
        for line in f["labels"]:
            line.reverse()
        other = analyze(f)
        self.assertEqual(other["tests"], out["tests"])
        a = out["measurements"][SPREAD]["comparisons"][0]
        b = other["measurements"][SPREAD]["comparisons"][0]
        self.assertEqual(a["left_out_px"], b["right_out_px"])

    def test_wider_step_preserves_visible_union_and_gap(self):
        for gap in (0, 12):
            f = frame([12] * 10, label=6)
            for y in range(44, 56):
                f["labels"][y][12:52] = [6] * 12 + [gap] * 16 + [6] * 12
            out = analyze(f)
            self.assertEqual(out["tests"][SPREAD], "?")
            self.assertIn("stride", out["cues"][SPREAD])
            b = out["profile"]["bands"][7]
            self.assertEqual(b["span_px"], 80)
            self.assertEqual(b["occupied_px"], 48)
            self.assertEqual(b["area_px2"], 24 * 6 * 10)
            self.assertEqual(out["scores"][SPREAD], 0.0)

    def test_offset_patch_in_intervening_band_blocks_spread(self):
        f = frame()
        for y in range(38, 44):
            f["labels"][y] = [0] * 14 + f["labels"][y][:-14]
        out = analyze(f)
        self.assertEqual(out["tests"], {NARROW: "1", SPREAD: "?"})
        self.assertIn("sideways", out["cues"][SPREAD])
        self.assertAlmostEqual(out["measurements"][SPREAD]["shared_span_fraction"], 11 / 24)

    def test_narrow_gap_in_pants_is_still_a_stride_candidate(self):
        f = frame(label=6)
        for y in range(44, 56):
            f["labels"][y][32] = 0
        out = analyze(f)
        self.assertEqual(out["tests"][SPREAD], "?")
        self.assertIn("stride", out["cues"][SPREAD])

    def test_isolated_speckle_does_not_change_profile_extent(self):
        f = frame()
        f["labels"][1][60] = 4
        self.assertEqual(analyze(f)["profile"]["extent_y"], [2, 62])

    def test_midpoint_label_transition_can_supply_clothing_context(self):
        f = frame()
        for y, row in enumerate(f["labels"]):
            for x, label in enumerate(row):
                if label:
                    row[x] = 4 if y < 32 else 5
        out = analyze(f)
        self.assertEqual(out["tests"], {NARROW: "1", SPREAD: "1"})
        self.assertEqual(out["regions"], {})

    def test_uncertainty_in_both_widths_and_resolution(self):
        out = analyze(frame((12, 12, 12, 10, 12, 12, 13, 15, 15, 15)))
        self.assertEqual(out["tests"], {NARROW: "?", SPREAD: "?"})
        lo, hi = out["measurements"][NARROW]["comparisons"][0]["joint_range"]
        self.assertAlmostEqual(lo, 1 - 21 / 23)
        self.assertAlmostEqual(hi, 1 - 19 / 25)
        f = frame()
        f["source_width"] = 8
        self.assertEqual(set(analyze(f)["tests"].values()), {"x"})

    def test_edge_occlusion_is_local_and_not_an_extra_width(self):
        for label in (8, 14, 16, 17):
            f = frame()
            for y in range(20, 26):
                f["labels"][y][39:43] = [label] * 4
            out = analyze(f)
            self.assertEqual(out["tests"], {NARROW: "x", SPREAD: "1"})
            self.assertIn("occlusion", out["cues"][NARROW])
            self.assertEqual(out["profile"]["rows"][18]["span"], 14)

    def test_weak_mask_and_side_crop_in_lower_bands(self):
        for reason in ("weak mask", "side crop", "interior occlusion"):
            f = frame()
            for y in range(44, 50):
                if reason == "side crop":
                    f["labels"][y][:16] = [7] * 16
                elif reason == "weak mask":
                    f["confidence"][y][16] = 0.3
                else:
                    f["labels"][y][33] = 16
            out = analyze(f)
            self.assertEqual(out["tests"], {NARROW: "1", SPREAD: "x"})
            self.assertIn(reason, out["cues"][SPREAD])
            self.assertIsNone(out["profile"]["span_change_per_y"][6])

    def test_crop_no_clothing_and_too_little_detail(self):
        clipped = frame()
        clipped["labels"][0] = clipped["labels"][1] = clipped["labels"][2][:]
        tiny = frame()
        tiny["source_height"] = 12
        for f in (clipped, tiny, frame(rows=2), frame(label=0), frame(label=8)):
            out = analyze(f)
            self.assertEqual(set(out["tests"].values()), {"x"})
            self.assertEqual(set(out["scores"].values()), {None})
            self.assertEqual(out["regions"], {})
            self.assertTrue(all(out["cues"].values()))
            json.dumps(out, allow_nan=False)

    def test_malformed_frames_and_nonfinite_values(self):
        for bad in (None, [], {}, {"width": 1}):
            with self.assertRaises(ValueError):
                analyze(bad)
        for key, value in (("width", True), ("height", 1.0), ("source_width", 0),
                           ("source_height", 2**10000), ("rgb", []), ("labels", None),
                           ("confidence", [[0]])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                analyze(dict(frame(), **{key: value}))
        for key, values in (("labels", (False, 18, -1, 4.0)), ("rgb", ([0, 0, True], [], [0, 0, 256])),
                            ("confidence", (float("nan"), float("inf"), -0.1, 1.1, True, None))):
            for value in values:
                f = frame()
                f[key][0][0] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    analyze(f)


if __name__ == "__main__":
    unittest.main()
