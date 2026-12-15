"""Offline integration of the recognition reader. No weights or private gallery required."""

from copy import deepcopy
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from runway_core import gallery
from runway_core.gallery.workflow import verified
from runway_core.observations.storage import dump
from runway_core.photo import roster
from runway_core.recognition import checks, workflow
from runway_core.recognition.__main__ import main
from runway_core.visual.adapters import digest


class FakeReader:
    def __init__(self):
        self.metadata = {"source": "test"}
        self.seen = []

    def predict(self, path, key):
        data = Path(path).read_bytes()
        if key != sha256(data).hexdigest():
            raise ValueError("Wrong photo")
        self.seen.append(key)
        size = 48
        labels = [[0] * size for _ in range(size)]
        if data[-1]:
            for y in range(4, 44):
                for x in range(16, 32):
                    labels[y][x] = 4 if y < 23 else 6
        return dict(width=size, height=size, source_width=72, source_height=108,
                    labels=labels, confidence=[[0.94] * size for _ in range(size)],
                    rgb=[[[60, 24, 12]] * size for _ in range(size)])


class Workflow(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folders = [self.root / n for n in ("A", "B")]
        for i, directory in enumerate(self.folders):
            directory.mkdir()
            for j in range(2):
                (directory / f"{j+1}.ppm").write_bytes(
                    b"P6\n1 1\n255\n" + bytes((0, 0, 2*i+j)))
        self.reader = FakeReader()

    def test_complete_draft_roundtrip(self):
        draft = workflow.analyze(self.folders, self.reader)
        self.assertEqual(len(set(self.reader.seen)), 4)
        self.assertIsNone(draft["previous"])
        self.assertNotIn(str(self.root), dump(draft))
        self.assertEqual(draft["packet"], roster.to_packet(draft["request"], draft["answers"]))
        self.assertEqual(dump(draft["analysis"]),
                         dump(gallery.analyze(draft["packet"], draft["analysis"]["plan"])))
        self.assertEqual(len(draft["similarity"]["pairs"]), 6)
        self.assertTrue(all(len(r["cues"]) == len(r["tests"]) == 18 for r in draft["rows"]))
        self.assertEqual(len(draft["review"]["queue"]), 4)
        self.assertEqual(draft["review"]["queue"][0]["priority"], "foreground")
        self.assertEqual(set(draft["rows"][0]["tests"].values()), {"x"})
        self.assertEqual(draft["rows"][0]["regions"], {})
        for pair in draft["similarity"]["pairs"]:
            if pair["left"] == 0:
                self.assertIsNone(pair["score"])
        self.assertEqual(draft["rows"][1]["tests"]["seg_pants"], "1")
        self.assertEqual(draft["automatic_sha256"], digest({
            k: v for k, v in draft.items() if k not in {"previous", "automatic_sha256"}}))

    def test_commands_and_full_replay(self):
        a = str(self.folders[0])
        target = self.root / "stored.json"
        with patch("runway_core.recognition.__main__.Segmenter", return_value=self.reader):
            current = main(["analyze", a])
            self.assertEqual(main(["packet", a]), current["packet"])
            self.assertEqual(main(["overview", a]), workflow.overview(current))
            target.write_text(dump(current))
            args = ["recheck", a, "--draft", str(target)]
            self.assertEqual(main(args)["status"], "reproduced")
            current["review"]["queue"].pop()
            target.write_text(dump(current))
            with self.assertRaisesRegex(ValueError, "differs"):
                main(args)
            target.write_text("null")
            with self.assertRaises(ValueError):
                main(["analyze", a, "--plan", str(target)])

    def test_label_free_pass_is_identical(self):
        independent = workflow.analyze(self.folders, FakeReader())
        def compare(path, rows, pairs):
            self.assertEqual(len(self.reader.seen), 4)
            self.assertEqual(len(pairs), 6)
            self.assertEqual(rows, independent["rows"])
            return {"example": True}
        with patch.object(checks, "compare", compare):
            result = workflow.analyze(self.folders, self.reader, compare="for test")
        self.assertEqual(result["previous"], {"example": True})
        result["previous"] = None
        self.assertEqual(verified(independent, result)["status"], "reproduced")

    def test_labels_cannot_modify_answers(self):
        def change(path, rows, pairs):
            rows[0]["tests"]["seg_belt"] = "1"
        with patch.object(checks, "compare", change), self.assertRaisesRegex(ValueError, "changed"):
            workflow.analyze(self.folders, self.reader, compare="x")

    def test_unrecognized_plan_fails_before_inference(self):
        with self.assertRaises(ValueError):
            workflow.analyze(self.folders, self.reader, {"pairs": [["hat", "shoe"]]})
        self.assertEqual(self.reader.seen, [])

    def test_model_and_photo_changes_during_analysis(self):
        actual = self.reader.predict
        def change(path, key):
            result = actual(path, key)
            self.reader.metadata["source"] = "changed"
            return result
        with patch.object(self.reader, "predict", change), self.assertRaisesRegex(ValueError, "Model"):
            workflow.analyze(self.folders, self.reader)
        def replace(path, key):
            result = actual(path, key)
            Path(path).write_bytes(b"P6\n1 1\n255\nabc")
            return result
        with patch.object(self.reader, "predict", replace), self.assertRaises(ValueError):
            workflow.analyze(self.folders, self.reader)

    def test_reassigned_answers_and_modified_definition(self):
        draft = workflow.analyze(self.folders, self.reader)
        request = deepcopy(draft["request"])
        request["definitions"]["seg_hat"] += " changed"
        with self.assertRaises(ValueError):
            roster.to_packet(request, draft["answers"])
        draft["answers"]["rows"][0]["sha256"] = self.reader.seen[1]
        with self.assertRaises(ValueError):
            roster.to_packet(draft["request"], draft["answers"])


class Retrieval(TestCase):
    def test_cutoff_ties_missing_evidence_and_nonadjacent_pairs(self):
        rows = [dict(gallery="a", number=n+1) for n in range(8)]
        pairs = [dict(left=i, right=j, score=None if j == 7 else 0.5)
                 for i, j in combinations(range(8), 2)]
        notes = {"a": {pair: dict(reading="direct", scope="upper")
                       for pair in [(1, 2), (1, 3), (1, 8)]}}
        scenarios = {"s": {"a": [[1, 2], [1, 2, 3], [1, 8]]}}
        result = checks.retrieval(rows, pairs, notes, scenarios)
        self.assertEqual(result["summary"]["direct"]["either_top5"], 0)
        self.assertEqual(result["nonadjacent"]["direct"]["pairs"], 2)
        self.assertEqual(result["scenarios"]["s"]["complete"], 1)
        self.assertEqual(result["comparisons"][0]["rank_ranges"], [[1, 6], [1, 6]])
        pairs[0]["score"] = 0.8
        result = checks.retrieval(rows, pairs, notes, scenarios)
        self.assertEqual(result["scenarios"]["s"]["mutual_top5"], 1)
        self.assertEqual(result["summary"]["direct"]["scored"], 2)
