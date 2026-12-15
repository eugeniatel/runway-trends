"""In-memory synthetic stills only. No media, model, compiler or file writes."""

from copy import deepcopy
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
import zlib

from runway_core.photo import extraction


BLACK, GRAY, WHITE = bytes(3), bytes([128]*3), bytes([255]*3)
RED, BLUE = bytes((255, 0, 0)), bytes((0, 0, 255))


def ppm(pixel, w=100, h=100):
    return (f"P6\n{w} {h}\n255\n".encode()
            + b"".join(pixel(x, y) for y in range(h) for x in range(w)))


def inspect(pixel, w=100, h=100):
    data = ppm(pixel, w, h)
    key = sha256(data).hexdigest()
    with patch.object(Path, "open", return_value=io.BytesIO(data)) as opened:
        result = extraction.extract({key: str(Path(__file__).resolve())})[key]
    opened.assert_called_once_with("rb")
    return result


class GridTests(unittest.TestCase):
    def test_uniform_primary_and_known_oklab_reference(self):
        result = inspect(lambda x, y: RED)
        self.assertEqual(result["quality"]["channel_endpoint"], 10000)
        region = result["wide"]["upper"]
        self.assertEqual(region["median_oklab"], [0.627955, 0.224863, 0.125846])
        self.assertEqual(region["chromatic_samples"], 1000)
        self.assertEqual(region["hue_bins"][1], 1000)
        self.assertEqual(result["proposals"], {
            "image_lightness_gap": "0", "image_edge_density": "0",
            "image_shared_hue": "1", "image_chromatic_share": "1"})

    def test_band_order_area_endpoint_counts_and_neighbors(self):
        result = inspect(lambda x, y: WHITE if y < 50 else BLACK)
        self.assertEqual(result["quality"]["near_black"], 5000)
        self.assertEqual(result["quality"]["near_white"], 5000)
        wide = result["wide"]
        self.assertEqual(wide["upper"]["box"], [30, 20, 70, 45])
        self.assertEqual(wide["lower"]["box"], [30, 55, 70, 80])
        self.assertEqual(wide["center"]["box"], [30, 20, 70, 80])
        self.assertEqual(wide["center"]["neighbor_pairs"], 39*60 + 40*59)
        self.assertEqual(wide["center"]["edges"], 40)
        self.assertEqual(wide["center"]["lightness_p10"], 0)
        self.assertEqual(wide["center"]["lightness_p90"], 1)
        self.assertEqual(wide["lower_minus_upper_oklab"], [-1, 0, 0])
        self.assertEqual(wide["median_color_distance"], 1)
        self.assertEqual(result["proposals"]["image_lightness_gap"], "1")

    def test_all_edges_achromatic_has_no_hue_angle(self):
        result = inspect(lambda x, y: WHITE if (x + y) % 2 else BLACK)
        self.assertEqual(result["wide"]["scores"]["image_edge_density"], 1)
        self.assertEqual(result["proposals"]["image_edge_density"], "1")
        self.assertEqual(result["proposals"]["image_shared_hue"], "0")
        self.assertEqual(result["wide"]["shared_hue_peaks_degrees"], [])
        self.assertEqual(sum(result["wide"]["center"]["hue_bins"]), 0)

    def test_circular_hue_windows_and_disjoint_colors(self):
        result = inspect(lambda x, y: bytes((255, 0, 150 if y < 50 else 120)))
        self.assertEqual(result["wide"]["upper"]["hue_bins"][23], 1000)
        self.assertEqual(result["wide"]["lower"]["hue_bins"][0], 1000)
        self.assertEqual(result["wide"]["shared_hue_peaks_degrees"], [0])
        self.assertEqual(result["wide"]["scores"]["image_shared_hue"], 1)
        other = inspect(lambda x, y: RED if y < 50 else BLUE)
        self.assertEqual(other["proposals"]["image_shared_hue"], "0")
        self.assertEqual(other["proposals"]["image_chromatic_share"], "1")
        self.assertGreater(other["wide"]["median_color_distance"], 0.5)

    def test_shared_hue_denominator_includes_neutral_samples(self):
        result = inspect(lambda x, y: RED if y < 50 or x == 50 else GRAY)
        self.assertEqual(result["wide"]["scores"]["image_shared_hue"], 1/40)
        self.assertEqual(result["narrow"]["scores"]["image_shared_hue"], round(1/30, 6))
        self.assertEqual(result["proposals"]["image_shared_hue"], "0")

    def test_box_sensitivity_and_guard_band_abstain(self):
        result = inspect(lambda x, y: GRAY if 35 <= x < 65 else RED)
        self.assertEqual(result["wide"]["scores"]["image_shared_hue"], 0.25)
        self.assertEqual(result["narrow"]["scores"]["image_shared_hue"], 0)
        self.assertEqual(result["proposals"]["image_shared_hue"], "?")
        self.assertEqual(result["proposals"]["image_chromatic_share"], "?")
        for key, (low, high) in extraction._LIMITS.items():
            with self.subTest(key=key):
                self.assertEqual(extraction._proposal(key, high, high), "1")
                self.assertEqual(extraction._proposal(key, low, low), "0")
                self.assertEqual(extraction._proposal(key, low, high), "?")
                self.assertEqual(extraction._proposal(key, high, None), "x")
                middle = (low + high) / 2
                self.assertEqual(extraction._proposal(key, middle, middle), "?")

    def test_resolution_is_specific_to_test_and_never_invented(self):
        result = inspect(lambda x, y: GRAY, 40, 20)
        self.assertEqual(result["proposals"]["image_shared_hue"], "x")
        self.assertEqual(result["proposals"]["image_chromatic_share"], "0")
        self.assertIsNone(result["narrow"]["scores"]["image_lightness_gap"])
        tiny = inspect(lambda x, y: bytes((10, 32, 9)), 1, 1)
        self.assertEqual(tiny["quality"]["samples"], 1)
        self.assertEqual(set(tiny["proposals"].values()), {"x"})
        self.assertEqual(tiny, json.loads(json.dumps(tiny, allow_nan=False)))

    def test_display_orientation_and_ties_on_decimated_grid(self):
        pixels = b"".join(bytes((i,)*3) for i in range(6))
        levels = {extraction._color((i,)*3): i for i in range(6)}
        expected = [
            [[0, 1, 2], [3, 4, 5]], [[2, 1, 0], [5, 4, 3]],
            [[5, 4, 3], [2, 1, 0]], [[3, 4, 5], [0, 1, 2]],
            [[0, 3], [1, 4], [2, 5]], [[3, 0], [4, 1], [5, 2]],
            [[5, 2], [4, 1], [3, 0]], [[2, 5], [1, 4], [0, 3]],
        ]
        for orientation, target in enumerate(expected, 1):
            info = dict(width=3, height=2, format="ppm", orientation=orientation)
            grid, _ = extraction._sample(info, pixels)
            self.assertEqual([[levels[p] for p in row] for row in grid], target)
        meta = dict(width=320, height=80, format="ppm", orientation=2)
        _, quality = extraction._sample(meta, (BLACK + WHITE) * (160*80))
        self.assertEqual(quality["samples"], 160*40)
        self.assertEqual(quality["near_black"], 160*40)


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.images = {f"/private/local/{i}": ppm(lambda x, y: color, 40, 40)
                       for i, color in enumerate((RED, GRAY, BLUE))}
        paths = {sha256(data).hexdigest(): path for path, data in self.images.items()}
        self.context = dict(paths=dict(reversed(list(paths.items()))), notes={}, metadata={})
        tests = dict(unseen="u", uncertain="?", hidden="x", visible="1", excluded="0")
        rows = [dict(number=n, sha256=key, source="operator locator", lower="unknown",
                     tests=tests.copy(), conflicts=["excluded", "visible"], regions={})
                for n, key in zip([1, 2, 1], paths)]
        self.packet = dict(version=1, features=list(tests), definitions={k: k for k in tests},
                           galleries=[dict(id="z", rows=rows[:2]), dict(id="a", rows=rows[2:])])

    def test_order_disputes_no_paths_no_mutation_and_exact_replay(self):
        original = deepcopy((self.packet, self.context))
        with patch.object(extraction, "_read", side_effect=self.images.__getitem__):
            result = extraction.analyze(self.packet, self.context)
            again = extraction.analyze(self.packet, self.context)
            independent = extraction.extract(self.context["paths"])
        self.assertEqual(original, (self.packet, self.context))
        self.assertEqual(result, again)
        encoded = json.dumps(result, allow_nan=False)
        self.assertNotIn("/private/local/", encoded)
        self.assertEqual(result, json.loads(encoded))
        self.assertFalse(result["calibration"]["automatic_acceptance"])
        self.assertEqual([(r["gallery"], r["number"]) for r in result["rows"]],
                         [("z", 1), ("z", 2), ("a", 1)])
        for row in result["rows"]:
            self.assertEqual(row["input_states"], dict(unseen="u", uncertain="?", hidden="x",
                                                       visible="?", excluded="?"))
            self.assertEqual(row["reopened"], dict(excluded="0", visible="1"))
            self.assertEqual(set(row["proposals"]), set(result["definitions"]))
            for key, value in independent[row["sha256"]].items():
                self.assertEqual(row[key], value)

    def test_raw_unexamined_input_and_different_answers_give_same_pixel_results(self):
        with patch.object(extraction, "_read", side_effect=self.images.__getitem__):
            expected = extraction.analyze(self.packet, self.context)
            for group in self.packet["galleries"]:
                for row in group["rows"]:
                    row.update(tests=dict.fromkeys(self.packet["features"], "u"), conflicts=[])
            self.context["notes"] = {"irrelevant": {"garments": {"tests": {"unseen": "1"}}}}
            actual = extraction.analyze(self.packet, self.context)
        for old, new in zip(expected["rows"], actual["rows"]):
            self.assertEqual(set(new["input_states"].values()), {"u"})
            for key in ("quality", "wide", "narrow", "proposals"):
                self.assertEqual(new[key], old[key])
        self.assertNotEqual(actual["rows"][0]["proposals"], actual["rows"][1]["proposals"])

    def test_no_partial_or_extra_roster(self):
        paths = self.context["paths"]
        with patch.object(extraction, "_read") as read:
            for bad in (None, {}, dict(paths={}), dict(paths={"a"*64: "/extra", **paths})):
                with self.assertRaises(ValueError):
                    extraction.analyze(self.packet, bad)
            self.packet["galleries"][0]["rows"][0]["number"] = 2
            with self.assertRaises(ValueError):
                extraction.analyze(self.packet, self.context)
            read.assert_not_called()

    def test_unreadable_or_changed_file_cannot_become_a_negative(self):
        for bad in (None, {}, {"bad": "/file"}, {"a"*64: "relative.ppm"},
                    {"b"*64: "https://invalid.example/"}, {"c"*64: str(Path(__file__).parent)}):
            with self.assertRaises(ValueError):
                extraction.extract(bad)
        with patch.object(extraction, "_read", return_value=next(iter(self.images.values()))):
            with self.assertRaisesRegex(ValueError, "mismatch"):
                extraction.extract({"a"*64: "/local"})

    def test_unusable_bytes_and_impossible_dimensions(self):
        for data in (b"", b"invalid", b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n",
                     b"P6\n1 1\n255\n12", b"P6\n1 1\n255\n1234", b"P6\n2 1\n12\n",
                     b"P6\n0 0\n255\n", b"P6\n9000 9000\n255\n"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                extraction._inspect(data)


def png(top, bottom):
    def chunk(name, payload):
        return (struct.pack(">I", len(payload)) + name + payload
                + struct.pack(">I", zlib.crc32(name + payload)))

    header = struct.pack(">IIBBBBB", 40, 40, 8, 6, 0, 0, 0)
    scan = (b"\0" + top*40)*20 + (b"\0" + bottom*40)*20
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(scan)) + chunk(b"IEND", b""))


def gray_jpeg():
    """32 x 64 all-zero DCT blocks, rotated 90 degrees using EXIF."""
    def segment(code, payload):
        return b"\xff" + bytes([code]) + struct.pack(">H", len(payload)+2) + payload

    exif = b"Exif\0\0II" + struct.pack("<HIHHHIHI", 42, 8, 1, 274, 3, 1, 6, 0) + bytes(2)
    table = b"\1" + bytes(16)
    return (b"\xff\xd8" + segment(225, exif) + segment(219, b"\0" + b"\1"*64)
            + segment(192, struct.pack(">BHHBBBB", 8, 64, 32, 1, 1, 17, 0))
            + segment(196, b"\0" + table + b"\x10" + table)
            + segment(218, b"\1\1\0\0\x3f\0") + bytes(8) + b"\xff\xd9")


@unittest.skipUnless(sys.platform == "darwin", "Requires macOS ImageIO and CoreGraphics")
class NativeTests(unittest.TestCase):
    def test_png_orientation_matches_rgb_and_does_not_composite_alpha(self):
        result = extraction._inspect(png(WHITE + b"\xff", BLACK + b"\xff"))
        self.assertEqual(result["wide"]["lower_minus_upper_oklab"], [-1, 0, 0])
        with self.assertRaisesRegex(ValueError, "transparent"):
            extraction._inspect(png(WHITE + b"\xff", RED + b"\x70"))

    def test_jpeg_raster_and_exif_orientation(self):
        result = extraction._inspect(gray_jpeg())
        self.assertEqual(result["image"]["orientation"], 6)
        self.assertEqual(result["quality"]["grid_width"], 64)
        self.assertEqual(result["quality"]["grid_height"], 32)
        self.assertAlmostEqual(result["wide"]["center"]["median_oklab"][0], 0.60, places=2)
        self.assertEqual(set(result["proposals"].values()), {"0"})

    def test_broken_jpeg_fails_closed_even_with_end_marker(self):
        with self.assertRaises(ValueError):
            extraction._inspect(b"\xff\xd8\xff\xd9")
