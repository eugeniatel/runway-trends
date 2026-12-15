"""Phase 17 development counts. All requests, masks and prior readings are synthetic."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from runway_core import baseline, runs
from runway_core.observations.storage import dump
from runway_core.photo import roster
from runway_core.recognition import checks, evaluation, workflow
from runway_core.visual.adapters import digest, parse


class Reader:
    metadata = dict(source="synthetic", sha256="a" * 64, revision="v1",
                    runtime={"engine": "test"}, settings={"size": 48})

    def predict(self, label, key):
        size = 48
        labels = [[0] * size for _ in range(size)]
        if label:
            for y in range(4, 44):
                labels[y][16:32] = [4 if y < 23 else label] * 16
        return dict(width=size, height=size, source_width=72, source_height=108, labels=labels,
                    confidence=[[0.94] * size] * size, rgb=[[[60, 24, 12]] * size] * size)


def draft(first=(6, 0, 6), *, identity="one", question="", history=True):
    definitions = workflow.definitions()
    definitions["seg_pants"] += question
    request = dict(version="photo-request-v1", guide=roster.GUIDE,
                   definitions=definitions, galleries=[])
    masks = {}
    for gallery, labels in (("A", first), ("B", (5, 6))):
        rows = []
        for number, label in enumerate(labels, 1):
            key = digest([identity, gallery, number])
            rows.append(dict(number=number, source=f"{gallery}/{number}", sha256=key))
            masks[key] = label
        request["galleries"].append(dict(id=gallery, rows=rows))
    request["request_sha256"] = digest(request)
    with patch.object(roster, "prepare", return_value=(request, masks)), patch.object(roster, "checked_paths"):
        result = workflow.analyze([], Reader())
    if history:
        result["previous"] = previous(result)
    return parse(dump(result))


def previous(result, *, second="configuration"):
    names = sorted(checks.MAPPING.values())
    ref = dict(version=1, definitions={k: "Prior " + k for k in names}, features=names + ["other"],
               galleries=deepcopy(result["request"]["galleries"]))
    ref["definitions"]["other"] = "Unmapped"
    for gallery, row in roster.positions(ref):
        row["tests"] = dict.fromkeys(ref["features"], "0")
        row["tests"].update(trouser_form="1", hue_echo="1")
        if (gallery, row["number"]) == ("A", 3):
            row["conflicts"] = ["trouser_form"]
    config = dict(reading="configuration", scope="outfit")
    links = {"A": {(1, 3): config, (2, 3): dict(config, reading=second)}, "B": {(1, 2): config}}
    rows = result["rows"]
    return dict(reference_sha256=digest(ref), config_sha256="b" * 64, source_sha256="c" * 64,
                scope=checks.LIMITS, definitions={k: ref["definitions"][k] for k in names},
                evaluation=evaluation.analyze(rows, ref, checks.MAPPING),
                retrieval=checks.retrieval(rows, result["similarity"]["pairs"], links,
                                           {"small": {"A": [[1, 3]]}}))


def refreeze(data):
    data["automatic_sha256"] = digest({k: v for k, v in data.items()
                                       if k not in ("previous", "automatic_sha256")})


class Baseline(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.draft = draft()
        cls.before = baseline.capture(cls.draft)

    def test_reproducible_and_capture_distinct_from_producer(self):
        b = self.before
        self.assertEqual(b, baseline.capture(parse(dump(self.draft))))
        self.assertEqual(b["capture"]["software_version"], runs.software_version())
        self.assertEqual(b["capture"]["methodology"]["edition"], "Edition 5")
        self.assertEqual(len(b["capture"]["methodology"]["sha256"]), 64)
        self.assertEqual(b["source"]["producer_software_version"], runs.software_version())
        self.assertEqual(b["source"]["producer_methodology"], b["capture"]["methodology"])
        self.assertEqual(b["source"]["runtime"], Reader.metadata["runtime"])
        self.assertEqual(b["source"]["settings"], Reader.metadata["settings"])
        self.assertEqual(b["source"]["draft_sha256"], digest(self.draft))
        self.assertEqual(b["source"]["questions_sha256"], digest(workflow.definitions()))
        self.assertEqual(baseline.compare(b, b)["status"], "comparable")
        self.assertFalse(baseline.compare(b, b)["changes"])

    def test_counts_keep_open_cells_and_cross_gallery_pairs(self):
        m = self.before["metrics"]
        overall = m["overall"]
        self.assertEqual(overall["cells"]["denominator"], 90)
        counts = overall["cells"]["counts"]
        self.assertEqual(counts["resolved"] + counts["unresolved"], 90)
        self.assertEqual(counts["unresolved"], sum(counts[k] for k in
                                                   ("ambiguous", "insufficient", "unexamined")))
        self.assertEqual(overall["geometry"]["denominator"], 10)
        self.assertEqual(overall["geometry"]["counts"]["resolved"], 8)
        self.assertEqual(overall["review"]["counts"]["foreground"], 1)
        self.assertEqual(overall["review"]["counts"]["with_open"], 5)
        self.assertEqual(overall["similarity"]["denominator"], 10)
        self.assertEqual(overall["similarity"]["counts"]["usable"], 6)
        self.assertEqual(m["cross_gallery_similarity"]["counts"]["usable"], 4)
        a = m["galleries"]["A"]
        self.assertEqual(a["similarity"]["denominator"], 3)
        self.assertEqual(a["similarity"]["counts"]["usable"], 1)
        self.assertEqual(a["detectors"]["seg_pants"]["counts"]["insufficient"], 1)

    def test_exposed_disputes_missed_positives_and_retrieval(self):
        checks = self.before["exposed"]["overall"]
        self.assertEqual(checks["agreement"]["mapped"]["denominator"], 35)
        pants = checks["detectors"]["seg_pants"]
        self.assertEqual(pants["mapped"]["counts"]["prior_disputed"], 1)
        self.assertEqual(pants["prior_positive"]["denominator"], 4)
        hue = checks["detectors"]["surface_hue_echo"]
        self.assertEqual(hue["jointly_resolved"]["denominator"], 4)
        self.assertEqual(hue["jointly_resolved"]["counts"]["opposites"], 4)
        self.assertEqual(hue["prior_positive"]["counts"], dict(
            without_model_positive=5, model_negative=4, model_unresolved=1))
        retrieval = checks["retrieval"]["configuration"]
        self.assertEqual(retrieval["coverage"], dict(denominator=3, counts={"scored": 2}))
        self.assertEqual(retrieval["ranking"]["denominator"], 3)
        self.assertEqual(retrieval["ranking"]["counts"], dict(either_top5=2, mutual_top5=2))
        self.assertEqual(checks["nonadjacent"]["configuration"]["ranking"]["denominator"], 1)

    def test_ties_straddling_five_do_not_count(self):
        a = baseline.capture(draft(first=(6,) * 7))["exposed"]["galleries"]["A"]
        self.assertEqual(a["retrieval"]["configuration"]["ranking"]["counts"]["either_top5"], 0)

    def test_tamper_and_reassigned_roster(self):
        data = deepcopy(self.draft)
        data["limits"].pop()
        with self.assertRaisesRegex(ValueError, "automatic_sha256"):
            baseline.capture(data)
        for section, key in (("review", "queue"), ("answers", "rows"), ("similarity", "positions"),
                             ("similarity", "pairs")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                data = deepcopy(self.draft)
                data[section][key].reverse()
                refreeze(data)
                baseline.capture(data)
        data = deepcopy(self.draft)
        data["rows"].reverse()
        refreeze(data)
        with self.assertRaisesRegex(ValueError, "roster"):
            baseline.capture(data)

    def test_history_outside_automatic_digest_is_checked(self):
        data = deepcopy(self.draft)
        data["previous"]["retrieval"]["comparisons"][0]["either_top5"] = False
        with self.assertRaisesRegex(ValueError, "retrieval"):
            baseline.capture(data)
        data = deepcopy(self.draft)
        data["previous"]["evaluation"]["rows"][0]["claims"]["seg_hat"]["model"] = "1"
        with self.assertRaisesRegex(ValueError, "evaluation"):
            baseline.capture(data)

    def test_regressions_and_changed_conditional_denominators(self):
        after = baseline.capture(draft(first=(0, 0, 6)))
        report = baseline.compare(self.before, after)
        self.assertEqual(report["status"], "qualified")
        flags = {c["metric"] for c in report["changes"] if c["possible_regression"]}
        self.assertTrue({"resolved", "usable", "insufficient", "without_model_positive"} <= flags)
        self.assertTrue(any(s["reason"] == "denominator changed" for s in report["skipped"]))
        self.assertTrue(any(s["reason"] == "scored neighbors changed" for s in report["skipped"]))
        self.assertFalse(any(c["metric"] == "opposites" for c in report["changes"]))

    def test_equal_denominator_different_members(self):
        after = baseline.capture(draft(first=(0, 6, 6)))
        report = baseline.compare(self.before, after)
        self.assertTrue(any(s["reason"] == "jointly resolved cells changed" for s in report["skipped"]))
        self.assertIn("automatic_sha256", report["changed_outputs"])

    def test_only_configuration_retrieval_decline_flagged(self):
        def scenario(labels):
            data = draft(first=labels, history=False)
            data["previous"] = previous(data, second="contradiction")
            return baseline.capture(data)
        report = baseline.compare(scenario((6, 6, 6, 5, 5, 5, 5)), scenario((6,) * 7))
        flags = {c["path"][-2]: c["possible_regression"] for c in report["changes"]
                 if c["metric"] == "either_top5"}
        self.assertEqual(flags, {"configuration": True, "contradiction": False})

    def test_changed_prior_selection_even_with_same_declared_hashes(self):
        data = deepcopy(self.draft)
        data["previous"] = previous(data, second="contradiction")
        report = baseline.compare(self.before, baseline.capture(data))
        self.assertEqual(report["status"], "qualified")
        self.assertEqual(report["drift"], ["history"])
        self.assertEqual(report["skipped"][0]["path"], ["exposed"])
        self.assertFalse(report["changes"])

    def test_changed_settings_qualify_but_method_drift_blocks(self):
        with patch.object(Reader, "metadata", dict(Reader.metadata, settings={"size": 64})):
            after = baseline.capture(draft())
        report = baseline.compare(self.before, after)
        self.assertEqual(report["status"], "qualified")
        self.assertIn("source.settings", report["drift"])
        method = dict(self.before["capture"]["methodology"], sha256="f" * 64)
        with patch.object(baseline, "_methodology", return_value=method):
            after = baseline.capture(self.draft)
        self.assertEqual(baseline.compare(self.before, after)["status"], "incomparable")

    def test_different_inputs_or_questions_block_all_deltas(self):
        for other in (draft(identity="two"), draft(question=" Different scope."), draft(first=(6, 6, 6, 6))):
            report = baseline.compare(self.before, baseline.capture(other))
            self.assertEqual(report["status"], "incomparable")
            self.assertFalse(report["changes"])

    def test_no_earlier_checks_and_changed_capture_environment(self):
        data = deepcopy(self.draft)
        data["previous"] = None
        with patch.object(runs, "software_version", return_value="changed"):
            after = baseline.capture(data)
        self.assertIsNone(after["exposed"])
        report = baseline.compare(self.before, after)
        self.assertEqual(report["status"], "qualified")
        self.assertIn("capture.software_version", report["drift"])
        self.assertEqual(report["skipped"][0]["path"], ["exposed"])
        self.assertNotIn("automatic_sha256", report["changed_outputs"])
        self.assertEqual(baseline.compare(after, after)["status"], "comparable")

    def test_missing_producer_qualifies_and_different_methods_block(self):
        old = deepcopy(self.draft)
        old.pop("producer")
        refreeze(old)
        legacy = baseline.capture(old)
        self.assertIsNone(legacy["source"]["producer_software_version"])
        for other in (legacy, self.before):
            report = baseline.compare(legacy, other)
            self.assertTrue(report["incomplete_producer"])
            self.assertEqual(report["status"], "qualified")
            self.assertEqual(report["changes"], [])
        changed = deepcopy(self.draft)
        changed["producer"]["software_version"] += "-changed"
        refreeze(changed)
        report = baseline.compare(self.before, baseline.capture(changed))
        self.assertEqual(report["status"], "qualified")
        self.assertIn("source.producer_software_version", report["drift"])
        changed["producer"]["methodology"]["sha256"] = "0" * 64
        refreeze(changed)
        self.assertEqual(baseline.compare(self.before, baseline.capture(changed))["status"],
                         "incomparable")

    def test_reject_edited_baseline(self):
        data = deepcopy(self.before)
        data["metrics"]["overall"]["geometry"]["counts"]["resolved"] = 0
        with self.assertRaisesRegex(ValueError, "checksum"):
            baseline.compare(self.before, data)

    def test_cli_round_trip_and_invalid_json(self):
        def run(*args):
            return subprocess.run([sys.executable, "-B", "-E", "-S", "-m", "runway_core.baseline", *args],
                                  cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        with TemporaryDirectory() as directory:
            source = Path(directory) / "input.json"
            saved = Path(directory) / "saved.json"
            source.write_text(dump(self.draft), encoding="utf-8")
            output = run("capture", source)
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertEqual(output.stdout, dump(self.before) + "\n")
            saved.write_text(output.stdout, encoding="utf-8")
            result = run("compare", saved, saved)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(parse(result.stdout)["status"], "comparable")
            source.write_text('{"rows":[],"rows":[]}', encoding="utf-8")
            error = run("capture", source)
            self.assertNotEqual(error.returncode, 0)
            self.assertFalse(error.stdout)
            self.assertIn("Duplicate", error.stderr)
