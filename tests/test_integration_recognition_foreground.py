"""Synthetic mask cases. No image files or model runtime required."""

from copy import deepcopy
import unittest

from runway_core.recognition.foreground import select, withhold


def empty(w=40, h=50):
    return dict(width=w, height=h, source_width=w * 3, source_height=h * 5,
                labels=[[0] * w for _ in range(h)], confidence=[[0.95] * w for _ in range(h)],
                rgb=[[[180, 120, 80] for _ in range(w)] for _ in range(h)])


def paint(grid, label, x0, x1, y0, y1):
    for y in range(y0, y1):
        grid["labels"][y][x0:x1] = [label] * (x1 - x0)
    return grid


class Foreground(unittest.TestCase):
    def test_accessories_with_a_small_gap_survive_no_chaining(self):
        data = paint(empty(), 7, 14, 26, 6, 44)
        paint(data, 16, 10, 13, 22, 28)
        paint(data, 10, 6, 9, 22, 28)
        before = deepcopy(data)
        result, trace = select(data)
        self.assertEqual(data, before)
        self.assertEqual(result["labels"][23][11], 16)
        self.assertEqual(result["labels"][23][7], 0)
        self.assertEqual(trace["box"], [10, 6, 26, 44])
        self.assertEqual(trace["dropped_labels"], {"10": 18})
        self.assertEqual(withhold(trace, {"seg_shoes": "0"}).keys(), {"seg_shoes"})

    def test_detached_container_is_neither_assigned_nor_denied(self):
        data = paint(empty(), 4, 14, 22, 6, 32)
        paint(data, 16, 25, 30, 22, 29)
        result, trace = select(data)
        self.assertEqual(result["labels"][22][26], 0)
        self.assertEqual(set(withhold(trace, {"seg_bag": "0", "seg_hat": "0"})), {"seg_bag"})
        self.assertFalse(withhold(trace, {"seg_bag": "1"}))

    def test_empty_and_competing_frames_withhold_everything(self):
        data = paint(empty(), 4, 10, 19, 6, 42)
        paint(data, 7, 21, 30, 6, 42)
        joined = paint(deepcopy(data), 4, 17, 25, 20, 25)
        paint(joined, 11, 12, 16, 7, 11)
        paint(joined, 11, 23, 28, 7, 11)
        for source in [empty(), data, joined]:
            masked, trace = select(source)
            self.assertFalse(trace["usable"])
            self.assertFalse(any(any(line) for line in masked["labels"]))
            self.assertTrue(withhold(trace, {"new_test": "1"}))

    def test_bad_grids(self):
        for key, value in (("labels", 18), ("labels", True), ("confidence", float("nan")),
                           ("confidence", -1), ("rgb", [1, 2, 999])):
            data = empty()
            data[key][0][0] = value
            with self.assertRaises(ValueError):
                select(data)
