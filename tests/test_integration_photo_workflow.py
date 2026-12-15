"""End-to-end private draft checks using only invented galleries and P6 images."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runway_core import gallery, photo
from runway_core.photo.__main__ import main
from runway_core.photo import roster, workflow
from runway_core.visual.adapters import digest


class Workflow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folders = []
        for i, name in enumerate(("Example-A", "Example-B")):
            path = self.root / name
            path.mkdir()
            self.folders.append(str(path))
            for j in range(2):
                pixels = bytes((i * 120, 30 + j * 90, 15)) * (64 * 96)
                (path / f"{j+1:03d}.ppm").write_bytes(b"P6\n64 96\n255\n" + pixels)
        self.defs = {"print": "Regular print", "tab": "Visible tab"}
        self.plan = dict(pairs=[["print", "tab"]])
        self.request, _ = photo.prepare(self.folders, self.defs)
        self.refs = [roster.identity(g, r) for g, r in roster.positions(self.request)]
        self.answers = dict(request_sha256=self.request["request_sha256"], reader="synthetic",
                            rows=[dict(self.refs[0], tests={"print": "1", "tab": "1"},
                                       cues={"print": "Grid across front", "tab": "Folded placket"})])

    def save(self, name, value):
        path = self.root / (name + ".json")
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def test_pixels_can_run_alone(self):
        packet = main(["scan", *self.folders])
        draft = gallery.analyze(packet, {})
        self.assertEqual(len(packet["features"]), 4)
        self.assertTrue(all(x.startswith("image_") for x in packet["features"]))
        self.assertEqual(draft["overview"]["trials"], 12)
        self.assertNotIn(str(self.root), str(draft))

    def test_unexamined_positions_retained_without_a_reader(self):
        request, _ = photo.prepare(self.folders[:1])
        draft = photo.analyze(request, self.folders[:1], {})
        self.assertEqual(draft["coverage"]["Example-A"]["readings"], {"u": 48})
        self.assertEqual(draft["results"]["quality"]["counts"]["unresolved"], 48)
        self.assertEqual(draft["analysis"]["overview"]["ranked"]["differences"], [])
        self.assertNotIn(str(self.root), str(draft))

    def test_new_region_evidence_changes_location_but_never_counts(self):
        records = [dict(ref, placements={}) for ref in self.refs]
        records[0]["placements"] = {
            "print": dict(regions=["torso"], still_cue="Grid across front"),
            "tab": dict(regions=["torso"], still_cue="Tab on front"),
        }
        locations = dict(version="regions-v1", definitions_sha256=digest(self.defs), rows=records)
        annotations = dict(request_sha256=self.request["request_sha256"], locations=locations)
        draft = photo.analyze(self.request, self.folders, self.plan,
                              answers=self.answers, annotations=annotations)
        self.assertEqual(draft["coverage"]["Example-A"]["localized"], 2)
        results = draft["analysis"]["results"]
        pair = results["relationships"]["galleries"][0]["pairs"][0]
        self.assertEqual(pair["regional"]["shared"], [1])
        self.assertEqual(pair["evidence"]["joint_unresolved"], [2])
        summary = workflow.overview(draft)
        self.assertEqual(summary["regional_pairs"]["Example-A"][0]["shared"], 1)
        self.assertEqual(summary["matching"]["positions"], 4)
        self.assertEqual(draft["analysis"], gallery.analyze(draft["packet"], self.plan))
        annotations["request_sha256"] = "bad"
        with self.assertRaises(ValueError):
            photo.analyze(self.request, self.folders, self.plan, annotations=annotations)

    def test_replay_checks_evidence_even_if_codes_do_not_change(self):
        request = main(["prepare", *self.folders, "--definitions", self.save("defs", self.defs)])
        self.assertEqual(request, self.request)
        inputs = [self.save("input", request), self.save("plan", self.plan)]
        extra = ["--folder", self.folders[0], "--folder", self.folders[1],
                 "--answers", self.save("answers", self.answers)]
        draft = main(["analyze", *inputs, *extra])
        check = ["recheck", *inputs, self.save("draft", draft), *extra]
        self.assertEqual(main(check)["status"], "reproduced")
        self.assertEqual(set(draft["results"]),
                         {"components", "regions", "views", "quality", "extraction", "matching"})
        self.answers["rows"][0]["cues"]["tab"] = "Folded tab near collar"
        self.save("answers", self.answers)
        with self.assertRaisesRegex(ValueError, "differs"):
            main(check)

    def test_comparison_does_not_overwrite_prior_reading(self):
        other = dict(self.answers, rows=[dict(self.refs[0], tests={"tab": "0"},
                                             cues={"tab": "Front fully visible, no tab"})])
        draft = photo.analyze(self.request, self.folders, self.plan,
                              answers=self.answers, reread=other)
        self.assertEqual(draft["reread"]["checked"], 1)
        self.assertEqual(draft["reread"]["opposite"], 1)
        self.assertEqual(draft["packet"]["galleries"][0]["rows"][0]["tests"]["tab"], "1")
        self.answers["reader"] = "different"
        provenance = draft["provenance"]
        self.assertEqual(provenance["inputs_sha256"], digest(provenance["sources"]))

    def test_supplemental_views_bound_to_semantic_request(self):
        views = dict(request_sha256=self.request["request_sha256"], version=1, records=[])
        photo.analyze(self.request, self.folders, self.plan, views_input=views)
        changed, _ = photo.prepare(self.folders, dict(self.defs, tab="Visible ankle tab"))
        with self.assertRaisesRegex(ValueError, "matching request"):
            photo.analyze(changed, self.folders, self.plan, views_input=views)
        with self.assertRaises(ValueError):
            photo.analyze({}, self.folders, self.plan)

    def test_wrong_photograph_in_stage_rejected(self):
        with patch("runway_core.photo.extraction.analyze", return_value={"rows": self.refs[::-1]}):
            with self.assertRaisesRegex(ValueError, "Position mismatch"):
                photo.analyze(self.request, self.folders, self.plan)
