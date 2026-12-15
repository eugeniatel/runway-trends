"""Replay three synthetic seasons from current evidence on a separate work database."""

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

from runway_core import db, evidence, trends
from runway_core.synthesis.replay import digest
from .phase9_fixture import HistoryFixture


def fingerprint(record):
    return digest({k: v for k, v in record.items() if k != "fingerprint"})


class HistoryReplay(HistoryFixture):
    def setUp(self):
        super().setUp()
        years = [2023, 2024, 2025]
        self.datasets = {}
        for year, marks in zip(years, ("00", "10", "11")):
            data = self.show("A", year, {"skirt": marks})
            self.datasets[data["event_id"]] = data
        events = {event: dict(measurements={"skirt": data["questions"]["skirt"]["pin"]})
                  for event, data in self.datasets.items()}
        self.plan = dict(houses=["A"], years=years, season="PF", line="RTW", positioning="women",
                         selection="Synthetic complete seasons", events=events, gaps=[],
                         questions={"skirt": dict(aliases={event: "skirt" for event in events})})

    def test_evidence_and_repeated_local_ids_stay_with_their_own_season(self):
        before = deepcopy(self.plan)
        changes = self.c.total_changes
        draft = trends.analyze(self.c, self.plan)
        self.assertEqual(self.plan, before)
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["plan"], before)
        self.assertEqual(draft["fingerprint"], fingerprint(draft))
        self.assertEqual(draft["datasets"], self.datasets)
        self.assertEqual(set(draft["results"]), {"skirt"})
        self.assertTrue({"panel", "history", "spread", "robustness", "findings"}
                        <= draft["results"]["skirt"].keys())
        for event, data in draft["datasets"].items():
            self.assertEqual(draft["sources"][event], evidence.registry(self.c, event)["sources"])
            source, = draft["sources"][event]
            self.assertEqual(source["source_id"], "studio")
            self.assertEqual(source["locator"], "urn:synthetic:" + event)
            question = data["questions"]["skirt"]
            self.assertEqual(question["pin"], before["events"][event]["measurements"]["skirt"])
            for row in question["payload"]["inputs"]:
                look = row["appearance_id"]
                review, answer = self._heads[event, "skirt", look]
                self.assertEqual(row["review_pins"], [review])
                self.assertEqual(row["revision_id"], answer)
                view, = row["evidence"]
                self.assertEqual((view["view_id"], view["source_id"]), ("v-" + look, "studio"))
        self.assertEqual(trends.recheck(self.c, json.loads(json.dumps(draft))), draft)
        self.assertEqual(self.c.total_changes, changes)
        self.assertFalse(self.c.in_transaction)

    def test_rehashed_edits_to_evidence_sources_or_results_are_rejected(self):
        draft = trends.analyze(self.c, self.plan)
        for edit in ("clue", "source", "results"):
            with self.subTest(edit=edit):
                changed = deepcopy(draft)
                if edit == "clue":
                    data = changed["datasets"]["A-2024"]
                    row = data["questions"]["skirt"]["payload"]["inputs"][0]
                    row["evidence"][0]["clue"] = "Invented replacement cue"
                    data["fingerprint"] = fingerprint(data)
                elif edit == "source":
                    changed["sources"]["A-2024"][0]["locator"] = "urn:synthetic:A-2023"
                else:
                    del changed["results"]["skirt"]
                changed["fingerprint"] = fingerprint(changed)
                self.assertNotEqual(changed["fingerprint"], draft["fingerprint"])
                with self.assertRaises(ValueError):
                    trends.recheck(self.c, changed)
        self.assertEqual(trends.recheck(self.c, draft), draft)

    def test_permission_change_then_corrected_middle_season_invalidates_replay(self):
        draft = trends.analyze(self.c, self.plan)
        evidence.set_permission(self.c, "A-2024", "studio", "publication", "denied",
                                reviewer="fixture", basis="Synthetic restriction", expected_revision=0)
        with self.assertRaises(ValueError):
            trends.recheck(self.c, draft)
        current = trends.analyze(self.c, self.plan)
        for event, sources in current["sources"].items():
            permission = sources[0]["permissions"]["publication"]
            self.assertEqual(permission["decision"], "denied" if event == "A-2024" else "unknown")
        self.assertNotEqual(current["fingerprint"], draft["fingerprint"])
        self.assertEqual(trends.recheck(self.c, current), current)
        self.revise("A-2024", "skirt", "a", "0")
        with self.assertRaises(ValueError):
            trends.recheck(self.c, current)
        with self.assertRaises(ValueError):
            trends.analyze(self.c, self.plan)

    def test_cli_file_and_stdin_replay_leave_the_work_database_unchanged(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "history.sqlite"
            with closing(sqlite3.connect(path)) as target:
                self.c.backup(target)
            plan = path.with_suffix(".json")
            plan.write_text(json.dumps(self.plan), encoding="utf-8")
            before = path.read_bytes()
            with closing(db.connect(path, readonly=True)) as reader:
                expected = trends.analyze(reader, self.plan)
            command = [sys.executable, "-B", "-E", "-S", "-m", "runway_core.trends", "--db", str(path)]
            first = subprocess.run(command + ["analyze", str(plan)], text=True, capture_output=True, timeout=30)
            self.assertEqual(first.returncode, 0, first.stderr)
            self.assertEqual(json.loads(first.stdout), expected)
            second = subprocess.run(command + ["recheck", "-"], input=first.stdout,
                                    text=True, capture_output=True, timeout=30)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(json.loads(second.stdout), expected)
            overview = subprocess.run(command + ["overview", "-"], input=first.stdout,
                                      text=True, capture_output=True, timeout=30)
            self.assertEqual(overview.returncode, 0, overview.stderr)
            self.assertEqual(json.loads(overview.stdout), trends.overview(self.c, expected))
            self.assertNotIn("urn:synthetic", overview.stdout)
            self.assertEqual(path.read_bytes(), before)
