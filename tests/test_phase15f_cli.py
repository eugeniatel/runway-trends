"""Exercise all six producers through the gallery CLI with invented data."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


def synthetic_gallery(name, codes):
    rows = []
    for number, (arc, ray, band) in enumerate(codes, 1):
        source = f"fixture/{name}/{number}"
        rows.append(dict(number=number, source=source,
                         sha256=sha256(source.encode()).hexdigest(),
                         tests=dict(arc=arc, ray=ray, band=band),
                         lower="fan" if number % 2 else "column",
                         conflicts=["ray"] if band == "x" else [],
                         regions={"arc": ["edge"]} if arc == "1" else {}))
    return dict(id=name, rows=rows)


class GalleryCLI(unittest.TestCase):
    def test_synthetic_end_to_end_replay_and_altered_prediction(self):
        raw = dict(version=1, features=["arc", "ray", "band"], galleries=[
            synthetic_gallery("Vesper", ["111", "00u", "11x", "1?0", "100"]),
            synthetic_gallery("Nacre", ["010", "11?", "u10", "0x1"])])
        plan = dict(pairs=[["arc", "ray"], ["ray", "band"]], subset="fan",
                    windows=[2, 3, 7], intervals={"Vesper": [[1, 2]]}, limit=1,
                    families={"compact": {"Vesper": [[1, 3]]}})
        with tempfile.TemporaryDirectory() as directory:
            source, request, saved = (Path(directory, s + ".json") for s in ("input", "plan", "draft"))
            source.write_text(json.dumps(raw), encoding="utf-8")
            request.write_text(json.dumps(plan), encoding="utf-8")

            def run(action, *extra):
                return subprocess.run(
                    [sys.executable, "-B", "-m", "runway_core.gallery", action, source, request, *extra],
                    cwd=Path(__file__).resolve().parents[1], text=True, capture_output=True, timeout=30)

            result = run("analyze")
            self.assertEqual(result.returncode, 0, result.stderr)
            draft = json.loads(result.stdout)
            self.assertEqual(draft["status"], "private_unreviewed_development")
            self.assertEqual(set(draft["results"]), {"evaluation", "discovery", "families",
                                                      "relationships", "reliability", "structure"})
            freeze = draft["results"]["evaluation"]
            self.assertEqual(freeze["plan"], plan)
            first, second = freeze["galleries"]
            self.assertEqual([first["id"], second["id"]], ["Vesper", "Nacre"])
            self.assertEqual(first["hypotheses"][0]["positions"],
                             {"1": [1], "0": [2, 5], "?": [3, 4]})
            self.assertEqual(second["hypotheses"][0]["positions"],
                             {"1": [2], "0": [1, 4], "?": [3]})
            for gallery in freeze["galleries"]:
                overview = draft["overview"]["galleries"][gallery["id"]]["pairs"]
                self.assertEqual(len(overview), len(gallery["hypotheses"]))
                for item, prediction in zip(overview, gallery["hypotheses"]):
                    self.assertEqual(item["features"], prediction["features"])
                    self.assertEqual(item["all"]["supported"], len(prediction["positions"]["1"]))
                    self.assertEqual(item["all"]["unresolved"], len(prediction["positions"]["?"]))

            saved.write_text(result.stdout, encoding="utf-8")
            replay = run("recheck", saved)
            self.assertEqual(replay.returncode, 0, replay.stderr)
            self.assertEqual(json.loads(replay.stdout)["status"], "reproduced")

            first["hypotheses"][0]["positions"]["1"] = [3]
            saved.write_text(json.dumps(draft), encoding="utf-8")
            changed = run("recheck", saved)
            self.assertNotEqual(changed.returncode, 0)
            self.assertIn("Draft differs", changed.stderr)
