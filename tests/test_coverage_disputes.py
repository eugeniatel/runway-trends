"""Gallery and photograph totals must reopen the same disputed observations."""

import unittest

from runway_core.gallery import analyze, inputs
from runway_core.photo import workflow
from tests.test_integration_gallery_inputs import example


class DisputedCoverage(unittest.TestCase):
    def test_positive_and_negative_reopen_together(self):
        raw = example()
        row = raw["galleries"][0]["rows"][0]
        row["conflicts"] = ["edge", "band"]
        summary = analyze(raw, {})["overview"]["galleries"]["first"]
        coverage = summary["coverage"]
        self.assertEqual(coverage["states"], {"1": 0, "0": 0, "?": 2, "x": 1, "u": 1})
        self.assertEqual(coverage["raw_states"], {"1": 1, "0": 1, "?": 0, "x": 1, "u": 1})
        self.assertEqual(coverage["with_regions"], 0)
        self.assertEqual(coverage["contested"], 2)
        self.assertEqual(row["tests"], {"edge": "1", "band": "0"})
        for feature in summary["features"]:
            self.assertEqual(feature["all"]["bounds"], [0, 2])

        data, _ = inputs.normalize(raw)
        results = {key: {"rows": []} for key in ("extraction", "components", "views")}
        photo = workflow._coverage(data, results)["first"]
        self.assertEqual(photo["disputed"], coverage["contested"])
        self.assertEqual(photo["readings"], {k: n for k, n in coverage["states"].items() if n})

    def test_undisputed_coverage_preserves_original_shape(self):
        raw = example()
        raw["galleries"][0]["rows"][0]["conflicts"] = []
        self.assertEqual(analyze(raw, {})["overview"]["galleries"]["first"]["coverage"], dict(
            positions=2, observations=4, states={"1": 1, "0": 1, "?": 0, "x": 1, "u": 1},
            contested=0, with_regions=1))
