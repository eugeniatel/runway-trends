"""Synthetic foreground grids only. No model, gallery or image access."""

import json
import unittest
from copy import deepcopy

from runway_core.recognition.garments import DEFINITIONS, analyze


def blank(width=20, height=42):
    return dict(width=width, height=height, source_width=width, source_height=height,
                labels=[[0] * width for _ in range(height)],
                confidence=[[0.0] * width for _ in range(height)],
                rgb=[[[10, 30, 50] for _ in range(width)] for _ in range(height)])


def paint(frame, label, left, top, right, bottom, score=0.95):
    for y in range(top, bottom):
        for x in range(left, right):
            frame["labels"][y][x] = label
            frame["confidence"][y][x] = score


def upright():
    frame = blank()
    paint(frame, 11, 8, 1, 12, 7)
    paint(frame, 4, 6, 7, 14, 17)
    paint(frame, 6, 6, 17, 14, 37, 0.85)
    paint(frame, 9, 6, 37, 10, 41)
    paint(frame, 10, 10, 37, 14, 41)
    return frame


def links(row, kind):
    return [r for r in row["relations"] if r["kind"] == kind]


class FrameTests(unittest.TestCase):
    def test_json_contract_and_replay(self):
        frame = upright()
        before = deepcopy(frame)
        row = analyze(frame)
        self.assertEqual(frame, before)
        self.assertEqual(row, analyze(frame))
        self.assertEqual(row, json.loads(json.dumps(row, allow_nan=False)))
        keys = {"seg_" + name for name in (
            "pants bag hat eyewear upper skirt dress belt scarf shoes upper_lower".split())}
        self.assertEqual(set(DEFINITIONS), keys)
        for key in ("tests", "cues", "scores"):
            self.assertEqual(set(row[key]), keys)
        for key, code in row["tests"].items():
            self.assertTrue(row["cues"][key])
            self.assertTrue(DEFINITIONS[key])
            self.assertIn(code, ("1", "0", "x", "?", "u"))
            score = row["scores"][key]
            self.assertTrue(score is None or (type(score) is float and 0 <= score <= 1))
        positive = {k for k, v in row["tests"].items() if v == "1"}
        self.assertLessEqual(set(row["regions"]), positive)
        self.assertEqual({k for p in row["components"] + row["relations"]
                          for k in p["features"]}, positive)
        ids = {p["id"] for p in row["components"]}
        self.assertEqual(len(ids), len(row["components"]))
        for r in row["relations"]:
            self.assertIn(r["subject"], ids)
            self.assertIn(r["target"], ids)
            self.assertNotEqual(r["subject"], r["target"])

    def test_invalid_frames(self):
        frame = blank(3, 4)
        for value in (None, [], {}, *({k: v for k, v in frame.items() if k != missing}
                                      for missing in frame)):
            with self.assertRaises(ValueError):
                analyze(value)
        for key, values in (
                ("width", [True, -1, 0, 3.0, 4]),
                ("source_height", [None, 0, False, "4"]),
                ("labels", [True, 4.0, 18, -1, None]),
                ("confidence", [False, -0.01, 1.01, float("inf"), float("nan"), "0.9"]),
                ("rgb", [[0, 0], [0, 1, 256], [False, 0, 0], [0, 0.0, 1], None])):
            for value in values:
                bad = deepcopy(frame)
                if key in {"width", "source_height"}:
                    bad[key] = value
                else:
                    bad[key][1][2] = value
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    analyze(bad)
        for key in ("labels", "confidence", "rgb"):
            bad = deepcopy(frame)
            bad[key][1].pop()
            with self.assertRaises(ValueError):
                analyze(bad)

    def test_background_and_dropped_mask(self):
        for frame in (blank(), blank(1, 1)):
            row = analyze(frame)
            self.assertEqual(set(row["tests"].values()), {"x"})
            self.assertEqual(set(row["scores"].values()), {None})
            self.assertEqual(row["components"], [])
            self.assertEqual(row["relations"], [])
            self.assertEqual(row["lower"], "uncertain")


class PatchTests(unittest.TestCase):
    def test_each_class_and_shoe_label(self):
        for label, name in ((1, "hat"), (3, "eyewear"), (4, "upper"), (5, "skirt"),
                            (6, "pants"), (7, "dress"), (8, "belt"), (9, "shoes"),
                            (10, "shoes"), (16, "bag"), (17, "scarf")):
            with self.subTest(label=label):
                frame = blank()
                paint(frame, label, 3, 2, 8, 6, 0.75)
                row = analyze(frame)
                key = "seg_" + name
                self.assertEqual(row["tests"][key], "1")
                self.assertEqual(row["scores"][key], 0.75)
                patch, = row["components"]
                self.assertEqual(patch["features"], [key])
                self.assertEqual(patch["label"], label)
                self.assertEqual(patch["seed"], [3, 2])
                self.assertEqual(patch["bbox"], [3, 2, 8, 6])
                self.assertEqual(patch["area"], 20)
                self.assertEqual(patch["boundary_edges"], {"background": 18})
                self.assertEqual(patch["regions"], [])

    def test_no_pooling_disconnected_pixels(self):
        frame = blank(128, 128)
        paint(frame, 6, 10, 10, 14, 13)
        paint(frame, 6, 14, 13, 18, 16)
        row = analyze(frame)
        self.assertEqual(row["tests"]["seg_pants"], "?")
        self.assertIn("12 < 24", row["cues"]["seg_pants"])
        self.assertEqual(row["components"], [])
        paint(frame, 6, 10, 13, 14, 16)
        row = analyze(frame)
        self.assertEqual(row["components"][0]["area"], 36)

    def test_low_confidence_bridge_and_boundary(self):
        frame = blank()
        paint(frame, 16, 1, 4, 8, 6)
        paint(frame, 16, 4, 4, 5, 6, 0.59)
        row = analyze(frame)
        self.assertEqual([p["area"] for p in row["components"]], [6, 6])
        self.assertEqual(row["relations"], [])
        self.assertEqual([p["boundary_edges"]["weak"] for p in row["components"]], [2, 2])

    def test_low_quality_never_becomes_negative(self):
        for score, code in ((0.0, "x"), (0.59, "x"), (0.60, "?"), (0.749, "?")):
            frame = upright()
            paint(frame, 1, 8, 1, 12, 3, score)
            row = analyze(frame)
            self.assertEqual(row["tests"]["seg_hat"], code)
            self.assertNotIn("seg_hat", row["regions"])
            self.assertIsNone(row["scores"]["seg_hat"])

    def test_thin_trace_and_upscaled_patch(self):
        frame = blank()
        paint(frame, 8, 1, 10, 18, 11)
        self.assertEqual(analyze(frame)["tests"]["seg_belt"], "?")
        paint(frame, 8, 1, 11, 18, 12)
        self.assertEqual(analyze(frame)["tests"]["seg_belt"], "1")
        frame["source_height"] = 4
        self.assertNotIn(analyze(frame)["tests"]["seg_belt"], ("0", "1"))

    def test_opportunity_is_local(self):
        frame = upright()
        row = analyze(frame)
        for key in ("seg_hat", "seg_eyewear", "seg_skirt", "seg_belt"):
            self.assertEqual(row["tests"][key], "0")
            self.assertEqual(row["scores"][key], 0.0)
        self.assertEqual(row["tests"]["seg_bag"], "x")
        paint(frame, 14, 4, 12, 6, 21)
        paint(frame, 15, 14, 12, 16, 21)
        paint(frame, 2, 8, 1, 12, 7)
        row = analyze(frame)
        self.assertEqual(row["tests"]["seg_bag"], "0")
        self.assertEqual(row["tests"]["seg_eyewear"], "x")
        paint(frame, 2, 8, 0, 12, 1)
        row = analyze(frame)
        self.assertNotIn("0", row["tests"].values())
        self.assertEqual(row["regions"], {})
        self.assertEqual(row["tests"]["seg_pants"], "1")

    def test_one_shoe_and_both_leg_contexts(self):
        frame = upright()
        paint(frame, 12, 6, 37, 10, 41)
        row = analyze(frame)
        self.assertEqual(row["tests"]["seg_shoes"], "1")
        self.assertEqual(row["regions"]["seg_shoes"], ["foot"])
        paint(frame, 12, 10, 37, 14, 41)
        self.assertEqual(analyze(frame)["tests"]["seg_shoes"], "x")
        paint(frame, 13, 10, 37, 14, 41)
        self.assertEqual(analyze(frame)["tests"]["seg_shoes"], "0")


class RelationshipTests(unittest.TestCase):
    def test_contact_and_order_are_separate(self):
        row = analyze(upright())
        self.assertEqual(row["tests"]["seg_upper_lower"], "1")
        self.assertAlmostEqual(row["scores"]["seg_upper_lower"], 0.85)
        above, = links(row, "above")
        self.assertEqual(above["columns"], 8)
        self.assertEqual(above["features"], ["seg_upper_lower"])
        self.assertEqual(sorted(r["edges"] for r in links(row, "borders")), [4, 4, 4, 8])
        self.assertFalse(links(row, "possible_overlap"))
        self.assertEqual(row["lower"], "trouser")
        self.assertEqual([p["label"] for p in row["components"]], [4, 6, 9, 10])

    def test_intervening_mask_does_not_create_contact(self):
        frame = upright()
        paint(frame, 8, 6, 16, 14, 18)
        row = analyze(frame)
        self.assertEqual(row["tests"]["seg_belt"], "1")
        above, = links(row, "above")
        pair = {above["subject"], above["target"]}
        self.assertTrue(all({r["subject"], r["target"]} != pair for r in links(row, "borders")))
        paint(frame, 8, 6, 18, 14, 19)
        self.assertEqual(analyze(frame)["tests"]["seg_upper_lower"], "?")

    def test_inverted_or_offset_masks_do_not_establish_alignment(self):
        for x, y in ((9, 11), (3, 1)):
            frame = blank()
            paint(frame, 4, 3, 6, 10, 11)
            paint(frame, 5, x, y, x + 7, y + 5)
            row = analyze(frame)
            self.assertEqual(row["tests"]["seg_upper_lower"], "?")
            self.assertFalse(links(row, "above"))
            if y == 1:
                self.assertEqual(row["lower"], "uncertain")

    def test_small_lower_fragment_does_not_determine_cohort(self):
        frame = upright()
        paint(frame, 12, 6, 17, 14, 37)
        paint(frame, 6, 6, 22, 10, 24)
        row = analyze(frame)
        self.assertEqual(row["tests"]["seg_pants"], "1")
        self.assertEqual(row["lower"], "uncertain")
        self.assertIn("1/8", row["lower_cue"])

    def test_several_lower_patches_can_align_without_reusing_an_edge(self):
        frame = upright()
        paint(frame, 5, 6, 17, 10, 37)
        row = analyze(frame)
        self.assertEqual(row["lower"], "uncertain")
        self.assertEqual(row["tests"]["seg_upper_lower"], "1")
        above = links(row, "above")
        self.assertEqual([r["columns"] for r in above], [4, 4])
        self.assertEqual(len({r["subject"] for r in above}), 1)
        self.assertEqual(len({r["target"] for r in above}), 2)

    def test_interruption_needs_more_than_box_overlap(self):
        frame = blank()
        paint(frame, 4, 2, 2, 12, 14)
        paint(frame, 0, 6, 6, 11, 11)
        paint(frame, 16, 7, 7, 10, 10)
        self.assertFalse(analyze(frame)["relations"])
        paint(frame, 16, 6, 6, 11, 11)
        row = analyze(frame)
        self.assertEqual(links(row, "borders")[0]["edges"], 20)
        overlap, = links(row, "possible_overlap")
        self.assertEqual(overlap["lines"], 10)
        self.assertEqual(overlap["features"], [])
        self.assertIn("depth unresolved", overlap["cue"])
        self.assertFalse(links(row, "above"))

    def test_dress_does_not_imply_an_upper_lower_pair(self):
        frame = upright()
        paint(frame, 7, 6, 7, 14, 37)
        row = analyze(frame)
        self.assertEqual(row["lower"], "skirt/dress")
        self.assertEqual(row["tests"]["seg_upper_lower"], "0")
        self.assertEqual(row["tests"]["seg_upper"], "0")
        self.assertEqual(row["tests"]["seg_dress"], "1")
        self.assertFalse(links(row, "above"))

    def test_cohort_preserves_competing_evidence(self):
        frame = upright()
        paint(frame, 5, 6, 17, 14, 37)
        self.assertEqual(analyze(frame)["lower"], "skirt/dress")
        for score in (0.4, 0.65, 0.9):
            paint(frame, 6, 6, 28, 14, 37, score)
            row = analyze(frame)
            self.assertEqual(row["tests"]["seg_skirt"], "1")
            self.assertEqual(row["lower"], "uncertain")
        self.assertEqual(row["tests"]["seg_pants"], "1")
        paint(frame, 12, 6, 17, 14, 37)
        self.assertEqual(analyze(frame)["lower"], "other")
