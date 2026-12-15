"""Portable tests of the local photo roster. Image decoding is exercised separately."""

from copy import deepcopy
from pathlib import Path
import tempfile
import unittest

from runway_core.photo import roster
from runway_core.visual.adapters import FixtureAdapter


class Roster(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "example"
        self.folder.mkdir()
        self.a = self.folder / "001.jpg"
        self.b = self.folder / "2.jpeg"
        self.a.write_bytes(b"\xff\xd8\xffA")
        self.b.write_bytes(b"\xff\xd8\xffB")
        self.defs = {"field": "Repeated motif", "edge": "Visible seam"}
        self.request, self.paths = roster.prepare([self.folder], self.defs)
        self.ids = [roster.identity(g, row) for g, row in roster.positions(self.request)]

    def answers(self):
        row = dict(self.ids[0], tests={"field": "1"}, cues={"field": "Two stars on sleeve"},
                   regions={"field": ["sleeve"]})
        return dict(request_sha256=self.request["request_sha256"], reader="synthetic", rows=[row])

    def test_reproducible_roster_and_missing_answers(self):
        self.assertEqual(self.paths, roster.checked_paths(self.request, [self.folder]))
        self.assertNotIn(str(self.root), str(self.request))
        first, second = roster.to_packet(self.request, self.answers())["galleries"][0]["rows"]
        self.assertEqual(first["tests"], {"field": "1", "edge": "u"})
        self.assertEqual(second["tests"], {"field": "u", "edge": "u"})
        self.assertEqual(first["regions"], {"field": ["sleeve"]})
        self.assertEqual(second["lower"], "unexamined")

    def test_reject_bad_answers(self):
        for patch in [dict(sha256="0" * 64), dict(number=True), dict(gallery="elsewhere"),
                      dict(cues={}), dict(cues={"field": " "}), dict(approved=True),
                      dict(tests={"field": "x"}), dict(tests={"field": True}),
                      dict(regions={"edge": ["hem"]}), dict(tests={"unknown": "u"})]:
            answers = self.answers()
            answers["rows"][0].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                roster.to_packet(self.request, answers)
        answers = self.answers()
        answers["rows"] *= 2
        with self.assertRaises(ValueError):
            roster.to_packet(self.request, answers)

    def test_stale_definition_and_reassigned_image(self):
        with self.assertRaisesRegex(ValueError, "distinct name"):
            roster.prepare([self.folder], dict(self.defs, bag="Baggy trouser leg"))
        request = deepcopy(self.request)
        request["definitions"]["edge"] = "New definition"
        with self.assertRaises(ValueError):
            roster.to_packet(request)
        new, _ = roster.prepare([self.folder], request["definitions"])
        with self.assertRaises(ValueError):
            roster.to_packet(new, self.answers())
        self.b.write_bytes(b"\xff\xd8\xffC")
        with self.assertRaises(ValueError):
            roster.checked_paths(self.request, [self.folder])

    def test_ambiguous_numbering_missing_or_duplicate_photo(self):
        for filename in ("1.jpg", "0.jpg", "back.jpg", "4.jpeg", "3.gif"):
            path = self.folder / filename
            path.write_bytes(b"\xff\xd8\xffC")
            with self.subTest(filename=filename), self.assertRaises(ValueError):
                roster.prepare([self.folder])
            path.unlink()
        self.b.write_bytes(self.a.read_bytes())
        with self.assertRaises(ValueError):
            roster.prepare([self.folder])

    def test_symlink_or_invalid_media(self):
        self.b.unlink()
        self.b.symlink_to(self.a)
        with self.assertRaises(ValueError):
            roster.prepare([self.folder])
        self.b.unlink()
        self.b.write_text("header", encoding="utf-8")
        with self.assertRaises(ValueError):
            roster.prepare([self.folder])

    def test_stateless_reader_is_bound_to_real_request(self):
        adapter = FixtureAdapter({"read/" + sha: dict(tests={"field": "x"},
                                                      cues={"field": "Sleeve obscured"})
                                  for sha in self.paths})
        answers = roster.read_with(adapter, self.request, [self.folder])
        packet = roster.to_packet(self.request, answers)
        self.assertTrue(all(row["tests"]["field"] == "x" for _, row in roster.positions(packet)))
        self.assertEqual(answers["reader"], adapter.version)
