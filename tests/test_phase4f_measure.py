"""Offline synthetic sRGB patches, known landmarks, masks and measurement pins."""

import json
import sqlite3
import unittest

from runway_core import beauty as b, evidence, observations as obs
from runway_core.db import migrate
from tests.test_phase3_observations import fixture, link


def patches(target=60, left=180, right=200):
    masks = dict(target=[], left=[], right=[])
    colors = dict(target=target, left=left, right=right)
    centers = dict(target=[7, 2], left=[2, 2], right=[12, 2])
    pixels = []
    for y in range(5):
        row = []
        for x in range(15):
            name = ("left", "target", "right")[x//5]
            masks[name].append([x, y])
            row.append([colors[name]]*3)
        pixels.append(row)
    return dict(pixels=pixels, centers=centers, masks=masks, reference="flanking skin")


class MeasurementTests(unittest.TestCase):
    def test_conversion_coordinates_median_and_shift_range(self):
        for actual, expected in zip(b.oklab([255, 0, 0]), (.62795536, .22486306, .12584630)):
            self.assertAlmostEqual(actual, expected, places=6)
        self.assertAlmostEqual(b.oklab([255]*3)[0], 1)
        self.assertEqual(b.oklab([0]*3), [0, 0, 0])
        data = patches()
        data["pixels"][2][7] = [234, 2, 1]  # median L survives one outlier
        result = b.local_contrast(**data)
        self.assertAlmostEqual(result["value"],
                               b.oklab([60]*3)[0]-(b.oklab([180]*3)[0]+b.oklab([200]*3)[0])/2)
        self.assertLess(result["reference_difference"], 0)
        self.assertEqual(result["samples"]["target"]["center"], [7, 2])
        self.assertEqual(result["samples"]["target"]["rgb"][4], [234, 2, 1])
        self.assertTrue(result["complete"])
        for flank in ("left", "right"):
            self.assertEqual(result["limits"][flank]["tested"], 9)
            self.assertLess(result["by_side"][flank]["delta_L_range"][1], 0)
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(result))["status"], "present")
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_references_disagree_and_shifts_change_order(self):
        result = b.local_contrast(**patches(90, 80, 200))
        self.assertLess(result["value"], 0)
        self.assertGreater(result["by_side"]["left"]["delta_lab"][0], 0)
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(result))["status"], "absent")
        data = patches()
        for row in data["pixels"]:
            row[8:10] = [[225]*3, [225]*3]
        result = b.local_contrast(**data)
        self.assertLess(result["value"], 0)
        self.assertGreater(result["delta_L_range"][1], 0)
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(result))["status"],
                         "indeterminate")

    def test_unusable_sites_withhold_color_and_displacement(self):
        clipped = b.local_contrast(**patches(right=255))
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(clipped))["status"],
                         "indeterminate")
        data = patches()
        data["masks"]["target"].remove([5, 0])  # outside central 3 by 3
        result = b.local_contrast(**data)
        self.assertFalse(result["complete"])
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(result))["status"],
                         "indeterminate")
        data["masks"]["target"].remove([6, 2])  # seam within main patch
        result = b.local_contrast(**data)
        self.assertIsNone(result["value"])
        self.assertEqual(b.assess("beauty_lip_darker", b.lip_contrast_cues(result))["status"],
                         "not_observable")
        for invalid in [dict(patch=2), dict(displacement=-1), dict(centers={}),
                        dict(pixels=[[[1]*3], []]), dict(masks=dict(data["masks"], target=[[2, 2]]))]:
            with self.assertRaises(ValueError):
                b.local_contrast(**dict(data, **invalid))
        with self.assertRaises(ValueError):
            b.lip_contrast_cues(b.local_contrast(**dict(patches(), reference="shoulders")))
        for color in [[False, 3, 5], [-1, 0, 0], [0, 0, 256], [0.1, 0.3, 0.4]]:
            with self.assertRaises(ValueError):
                b.oklab(color)

    def test_signed_projection_landmarks(self):
        for key, landmarks, view, expected in [
            ("hair_drop", dict(shoulder=[10, 20], waist=[10, 70], main_edge=[10, 55]), "rear", .7),
            ("hair_drop", dict(shoulder=[10, 20], waist=[10, 70], main_edge=[10, 10]), "rear", -.2),
            ("hair_drop", dict(shoulder=[10, 20], waist=[10, 70], main_edge=[10, 80]), "rear", 1.2),
            ("part_offset", dict(left_head=[0, 4], right_head=[40, 4],
                                 midline=[21, 4], part=[17, 4]), "front", -.1),
            ("eye_extension", dict(inner=[12, 4], outer=[6, 12], wing=[3, 16]), "front", .5),
            ("lip_offset", dict(left_corner=[0, 1], right_corner=[20, 1],
                                border=[10, 8], colored_edge=[10, 9]), "front", .05),
            ("nail_projection", dict(base=[1, 5], digit_tip=[11, 5], free_edge=[13, 5],
                                     wall_a=[7, 3], wall_b=[8, 7]), "detail", .5),
        ]:
            with self.subTest(kind=key):
                m = b.placement(key, landmarks, suitable=True, view=view)
                self.assertAlmostEqual(m["value"], expected)
                self.assertEqual(m["landmarks"], landmarks)
                self.assertIsNone(b.placement(key, landmarks, suitable=False, view=view,
                                              limitation="Foreshortened")["value"])

    def test_hidden_drawn_or_degenerate_reference(self):
        hidden = dict(inner=None, outer=[6, 12], wing=[3, 16])
        self.assertIsNone(b.placement("eye_extension", hidden, suitable=True, view="front")["value"])
        zero = dict(shoulder=[0, 3], waist=[1, 3], main_edge=[4, 2])
        self.assertIsNone(b.placement("hair_drop", zero, suitable=True, view="rear")["value"])
        self.assertIsNone(b.placement("hair_drop", zero, suitable=True, view="front")["value"])
        with self.assertRaises(ValueError):
            b.placement("eye_extension", dict(hidden, inner=[float("inf"), 0]),
                        suitable=True, view="front")

    def test_mask_union_and_increment_against_fixed_fashion_scope(self):
        support = [(x, 0) for x in range(10)]
        result = b.contribution(support[:5], dict(hair=support[3:7], temple=support[6:8]),
                                assessable=support)
        self.assertEqual(result["regions"], dict(hair=4, temple=2))
        self.assertEqual([result[k] for k in ("field_union", "overlap", "net_added", "combined")],
                         [5, 2, 3, 8])
        self.assertEqual(result["value"], .5)
        with self.assertRaises(ValueError):
            b.contribution(support[:5], dict(hair=support[6:]), assessable=support[:9])

    def test_measurement_pinned_to_draft_and_disputed_match(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        migrate(db)
        fixture(db)
        key = "beauty_lip_darker"
        pin = obs.define_rule(db, key, b.FEATURES[key], author="test", reason="Test")
        obs.add_entity(db, "E", "a", "lip", "region", "Lower lip", subject_id="A")
        payload = b.local_contrast(**patches())
        answer = b.assess(key, b.lip_contrast_cues(payload))
        draft = obs.record(db, "E", "lip", key, rule_revision=pin, author="test", origin="software",
                           method=b.METHOD, region="lower_lip", state_id="approach", side="central",
                           evidence=[link(clue="Three clean patches on the same row")], **answer)
        m = obs.derive(db, "E", "measurement", "contrast", scope="Synthetic lower lip only",
                       payload=payload, inputs=[draft], author="test", origin="software",
                       method=b.METHOD, reason="Test calculation")
        self.assertEqual(obs.detail(db, "E", m)["payload"], payload)
        self.assertEqual(obs.trace(db, "E", m)[0]["rule_revision"], pin)
        evidence.review(db, "E", "front", "disputed", "a", reviewer="tester",
                        basis="Synthetic discrepancy", expected_revision=1)
        self.assertFalse(obs.detail(db, "E", m)["current"])
