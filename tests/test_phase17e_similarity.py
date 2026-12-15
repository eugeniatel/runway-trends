"""Synthetic segmented grids only. No model, media, database or prior readings."""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations
import json
import unittest

from runway_core.recognition.similarity import analyze, describe


def _frame(rule=None, width=24, height=40):
    if rule is None:
        rule = lambda x, y: (4 if y < 20 else 5) if 4 <= y < 36 and 6 <= x < 18 else 0
    labels = [[rule(x, y) for x in range(width)] for y in range(height)]
    return dict(width=width, height=height, source_width=width * 10, source_height=height * 10,
                labels=labels, confidence=[[0.9] * width for _ in range(height)],
                rgb=[[[15, 45, 90] for _ in range(width)] for _ in range(height)])


def _row(n, frame, gallery="a"):
    return dict(gallery=gallery, number=n, sha256=sha256((gallery + str(n)).encode()).hexdigest(),
                descriptor=describe(frame))


def _pair(left, right):
    return analyze([_row(1, left), _row(2, right)])["pairs"][0]


class ProfileTests(unittest.TestCase):
    def test_color_accessories_background_and_prior_fields_do_not_vote(self):
        f = _frame()
        changed = deepcopy(f)
        for y in range(f["height"]):
            for x in range(f["width"]):
                if x < 4:
                    changed["labels"][y][x] = (1, 8, 9, 16, 17)[y % 5]
                changed["rgb"][y][x] = [250, 3, 140] if x >= 4 else [x, y, 10]
        changed.update(tests={"pretend": "1"}, prior={"family": "guess"})
        before = deepcopy(changed)
        self.assertEqual(describe(f), describe(changed))
        self.assertEqual(changed, before)
        pair = _pair(f, changed)
        self.assertEqual(pair["score"], 1)
        self.assertIsNone(pair["contrast"])

    def test_translation_zoom_grid_stretch_and_original_aspect(self):
        f = _frame()
        moved = _frame(lambda x, y: f["labels"][y-2][x-2])
        zoom = _frame(lambda x, y: f["labels"][y//2][x//2], 48, 80)
        stretch = _frame(lambda x, y: f["labels"][y][x//2], 48, 40)
        self.assertLess(_pair(f, stretch)["shape"], 1)
        stretch["source_width"] = f["source_width"]
        for other in (moved, zoom, stretch):
            pair = _pair(f, other)
            self.assertEqual(pair["score"], 1)
            self.assertEqual(pair["upper"], 1)
            self.assertEqual(pair["lower"], 1)

    def test_identical_inventory_different_placement(self):
        left = _frame(lambda x, y: (4 if x < 12 else 5) if 6 <= x < 18 else 0)
        right = _frame(lambda x, y: (5 if x < 12 else 4) if 6 <= x < 18 else 0)
        pair = _pair(left, right)
        self.assertEqual(pair["shape"], 1)
        self.assertLess(pair["layout"], 0.5)
        self.assertLess(pair["score"], 1)
        self.assertEqual(pair, _pair(right, left))

    def test_matching_area_different_flare_and_center(self):
        def shape(y):
            return 4 if y < 20 else 8
        a = _frame(lambda x, y: 7 if 12 - shape(y) <= x < 12 + shape(y) else 0)
        b = _frame(lambda x, y: a["labels"][39-y][x])
        c = _frame(lambda x, y: a["labels"][y][(x - (2 if y < 20 else -2)) % 24])
        for changed in (b, c):
            pair = _pair(a, changed)
            self.assertEqual(pair["layout"], 1)
            self.assertLess(pair["shape"], 1)
            self.assertIsNone(pair["upper"])
            self.assertIsNone(pair["lower"])

    def test_gap_does_not_count_as_filled_span(self):
        f = _frame()
        split = deepcopy(f)
        for line in split["labels"]:
            line[10:14] = [0] * 4
        pair = _pair(f, split)
        self.assertLess(pair["shape"], 1)
        self.assertLess(pair["layout"], 1)

    def test_localize_a_change_within_a_single_class(self):
        straight = _frame(lambda x, y: 7 if 6 <= x < 18 else 0)
        flare = _frame(lambda x, y: straight["labels"][y][x] if y < 29
                       else 7 if 2 <= x < 22 else 0)
        pair = _pair(straight, flare)
        self.assertEqual(pair["thirds"][:2], [1, 1])
        self.assertLess(pair["thirds"][2], 1)
        self.assertIsNone(pair["lower"])

    def test_contrast_orientation_placement_and_polarity(self):
        def stripe(test, invert=False):
            f = _frame()
            for y, row in enumerate(f["rgb"]):
                for x in range(len(row)):
                    row[x] = [220, 15, 32] if test(x, y) != invert else [10, 55, 60]
            return f
        left = stripe(lambda x, y: x == 7)
        inverted = stripe(lambda x, y: x == 7, True)
        self.assertEqual(_pair(left, inverted)["contrast"], 1)
        for moved in (stripe(lambda x, y: x == 16), stripe(lambda x, y: y == 8)):
            pair = _pair(left, moved)
            self.assertEqual(pair["shape"], 1)
            self.assertEqual(pair["layout"], 1)
            self.assertEqual(pair["contrast"], 0)
            self.assertLess(pair["score"], _pair(left, inverted)["score"])

    def test_scope_can_reverse_neighbors_and_does_not_propagate(self):
        original = _frame()
        same_upper = _frame(lambda x, y: original["labels"][y][x] if y < 20
                            else 6 if y < 29 and 2 <= x < 22 else 0)
        same_lower = _frame(lambda x, y: original["labels"][y][x] if y >= 20
                            else 4 if 4 <= y < 20 and 7 <= x < 17 else 0)
        result = analyze([_row(1, original), _row(2, same_upper), _row(3, same_lower)])
        ranks = result["neighbors"][0]["within"]
        self.assertEqual(ranks["score"], [2, 1])
        self.assertEqual(ranks["upper"], [1, 2])
        self.assertEqual(ranks["lower"], [2, 1])
        first, second, third = result["pairs"]
        self.assertEqual(first["upper"], 1)
        self.assertEqual(second["lower"], 1)
        self.assertLess(third["upper"], 1)
        self.assertLess(third["lower"], 1)
        self.assertFalse(result["automatic_merges"])


class CoverageTests(unittest.TestCase):
    def test_missing_masks_confidence_crop_and_sparse_or_fragmented_support(self):
        blank = _frame(lambda x, y: 0)
        tiny = _frame(lambda x, y: 4 if 2 <= x <= 4 else 0, 6, 4)
        clipped = _frame(lambda x, y: 7 if x < 20 else 0)
        weak = _frame()
        for line in weak["confidence"]:
            line[:] = [0.2] * len(line)
        fragment = _frame(lambda x, y: 7 if 7 <= x < 17 and (y < 6 or y > 33) else 0)
        rows = [_row(i, f) for i, f in enumerate([blank, tiny, clipped, weak, fragment, _frame()], 1)]
        result = analyze(rows)
        self.assertEqual(result["uncertainty"]["unscored"], 15)
        for pair in result["pairs"]:
            self.assertIsNone(pair["score"])
            self.assertLess(pair["bands"], 8)
        self.assertIn("edge_crop", result["positions"][2]["flags"]["ensemble"])
        self.assertIn("weak_mask", result["positions"][3]["flags"]["ensemble"])
        self.assertTrue(all(not n["within"]["score"] for n in result["neighbors"]))

    def test_partial_support_stays_visible(self):
        whole = _frame()
        blocked = deepcopy(whole)
        blocked["labels"][17:23] = [[0] * 24 for _ in range(6)]
        blocked["labels"][26][5] = 16
        result = analyze([_row(1, whole), _row(2, blocked)])
        pair = result["pairs"][0]
        self.assertLess(pair["bands"], 12)
        self.assertIsNotNone(pair["score"])
        self.assertIn("possible_occlusion", result["positions"][1]["flags"]["ensemble"])

    def test_accessory_mask_never_substitutes_for_a_narrower_edge(self):
        base = _frame()
        for label in (8, 16, 17):
            blocked = deepcopy(base)
            for row in blocked["labels"][22:30]:
                row[13:20] = [label] * 7
            pair = _pair(base, blocked)
            self.assertEqual(pair["shape"], 1)
            self.assertLess(pair["bands"], 12)
            self.assertEqual(pair["upper"], 1)
            self.assertIsNone(pair["lower"])

    def test_all_pairs_and_separate_rankings_with_ties(self):
        f = _frame()
        rows = [_row(i, f, "a" if i % 2 else "b") for i in range(1, 15)]
        rows.append(_row(8, _frame(lambda x, y: 0), "a"))
        result = analyze(rows)
        self.assertEqual([(p["left"], p["right"]) for p in result["pairs"]],
                         list(combinations(range(len(rows)), 2)))
        self.assertEqual(result["neighbors"][0]["within"]["score"], [2, 4, 6, 8, 10])
        self.assertEqual(result["neighbors"][1]["across"]["score"], [0, 2, 4, 6, 8])
        self.assertEqual(result["neighbors"][-1]["across"]["score"], [])
        self.assertEqual(result["uncertainty"]["unscored"], 14)
        self.assertEqual(analyze([])["pairs"], [])
        self.assertEqual(analyze(rows[:1])["neighbors"][0]["within"]["score"], [])

    def test_json_replay_repeat_reference_and_input_immutability(self):
        rows = [_row(3, _frame()), _row(1, _frame(), "b")]
        rows[1]["sha256"] = rows[0]["sha256"]
        before = deepcopy(rows)
        result = analyze(rows)
        self.assertEqual(rows, before)
        self.assertTrue(result["pairs"][0]["repeated_source"])
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)),
                         analyze(json.loads(json.dumps(rows, allow_nan=False, sort_keys=True))))
        result["positions"][0]["flags"]["ensemble"].append("test")
        self.assertEqual(rows, before)


class ValidationTests(unittest.TestCase):
    def test_invalid_frames(self):
        f = _frame()
        for bad in (None, [], {}, dict(f, height=True), dict(f, source_width=0),
                    dict(f, labels=[]), dict(f, rgb=None), dict(f, confidence=[[1]])):
            with self.assertRaises(ValueError):
                describe(bad)
        for key, values in (("labels", [-1, 18, True, 5.0]), ("rgb", [[0], [0, -1, 0], [3, 256, 1]]),
                            ("confidence", [None, True, -0.5, float("inf"), float("nan")])):
            for value in values:
                bad = deepcopy(f)
                bad[key][0][0] = value
                with self.assertRaises(ValueError):
                    describe(bad)

    def test_invalid_positions(self):
        row = _row(1, _frame())
        for bad in (None, {}, [None], [{}], [row, row], [dict(row, gallery=" ")],
                    [dict(row, number=True)], [dict(row, sha256="wrong")],
                    [dict(row, descriptor=None)], [dict(row, descriptor={})]):
            with self.assertRaises(ValueError):
                analyze(bad)

    def test_invalid_descriptors(self):
        for key, value in (("grid", [2, -1]), ("version", None), ("profiles", [])):
            row = _row(1, _frame())
            row["descriptor"][key] = value
            with self.assertRaises(ValueError):
                analyze([row])
        for i, value in enumerate([-1, True, 0, float("nan"), [0] * 12, [float("inf")] * 6]):
            row = _row(1, _frame())
            row["descriptor"]["profiles"]["ensemble"]["bands"][0][i] = value
            with self.assertRaises(ValueError):
                analyze([row])
