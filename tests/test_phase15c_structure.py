"""Synthetic published galleries only. No media, measurement or review inputs."""

from copy import deepcopy
from itertools import product
import json
import unittest

from runway_core.gallery.structure import analyze


def gallery(a, b=None, name="g"):
    if b is None:
        b = "0" * len(a)
    assert len(a) == len(b)
    rows = [dict(number=i, lower="other", tests={"a": x, "b": y}, conflicts=[], regions={})
            for i, (x, y) in enumerate(zip(a, b), 1)]
    return dict(id=name, rows=rows)


def plan(**changes):
    spec = dict(pairs=[], families={}, subset="other", windows=[1, 2], intervals={}, limit=10)
    spec.update(changes)
    return spec


def report(a, b=None, **changes):
    data = dict(features=["a", "b"], galleries=[gallery(a, b)])
    return analyze(data, plan(**changes))["galleries"][0]


class GalleryRhythm(unittest.TestCase):
    def test_equal_counts_different_rhythm(self):
        g = report("11100", "10101", pairs=[["a", "b"]])
        a, b = g["series"]["a"], g["series"]["b"]
        self.assertEqual(a["counts"], b["counts"])
        self.assertEqual([r["length"] for r in a["runs"]], [3])
        self.assertEqual([r["length"] for r in b["runs"]], [1, 1, 1])
        self.assertTrue(a["runs"][0]["open_left"])
        self.assertFalse(a["runs"][0]["open_right"])
        self.assertEqual(a["transitions"]["11"]["after"], [1, 2])
        self.assertEqual(a["transitions"]["11"]["conditional"], 2/3)
        self.assertEqual(b["transitions"]["10"]["known_starts"], 2)
        self.assertEqual(b["transitions"]["10"]["conditional"], 1)
        self.assertEqual(b["returns"], [[1, 3], [3, 5]])
        self.assertEqual(b["alternating_spans"], [[1, 5]])
        self.assertEqual(g["recurring"], ["a", "b", "a+b"])
        self.assertEqual(g["series"]["a+b"]["returns"], [[1, 3]])
        self.assertEqual([r["positions"] for r in g["return_cues"]], [[1, 3], [3, 5]])
        self.assertEqual(g["return_cues"][1]["earlier_only"], ["a"])

    def test_incomplete_gaps_and_supported_return(self):
        s = report("1?1x1u10?001001")["series"]["a"]
        self.assertEqual(s["unresolved_positions"], [2, 4, 6, 9])
        self.assertEqual(s["returns"], [[12, 15]])
        self.assertEqual(s["gaps"][3], dict(start=7, end=12, kind="separated_sightings",
                         distance=5, intervening=4, longest_no_cue_limits=[2, 4], unresolved=[9]))
        self.assertEqual(s["gaps"][4]["longest_no_cue_limits"], [2, 2])
        self.assertTrue(s["runs"][0]["open_right"])
        self.assertTrue(s["runs"][1]["open_left"])
        self.assertEqual(s["transitions"]["11"]["after"], [])
        self.assertEqual(s["transitions"]["11"]["unresolved_after"], [1, 2, 3, 4, 5, 6])

    def test_one_center_has_one_value_for_both_edges(self):
        s = report("1?1", "111", pairs=[["a", "b"]])["series"]["a+b"]
        self.assertIsNone(s["transitions"]["11"]["count"])
        self.assertIsNone(s["transitions"]["11"]["conditional"])
        self.assertEqual(s["returns"], [])
        no, yes = [s["hypothetical_fill"][k] for k in ("0", "1")]
        self.assertEqual((no["runs"], no["returns"], no["positive_adjacencies"]), (2, 1, 0))
        self.assertEqual((yes["runs"], yes["returns"], yes["positive_adjacencies"]), (1, 0, 2))
        self.assertEqual(yes["longest_run"], 3)
        self.assertEqual(no["boundaries"][0]["strongest"]["decrease"], [1])
        self.assertEqual(yes["boundaries"][0]["strongest"]["decrease"], [])

    def test_conflicts_reopen_both_positive_and_negative(self):
        g = gallery("101", "011")
        for row in g["rows"][:2]:
            row["conflicts"] = ["a"]
        data = dict(features=["a", "b"], galleries=[g])
        result = analyze(data, plan(pairs=[["a", "b"]]))["galleries"][0]
        a = result["series"]["a"]
        self.assertEqual(result["reopened"]["a"], [1, 2])
        self.assertEqual(a["codes"], ["?", "?", "1"])
        self.assertEqual(a["first_supported"], 3)
        self.assertEqual(a["possible_earlier"], [1, 2])
        self.assertEqual(result["series"]["a+b"]["codes"], ["0", "?", "1"])
        self.assertEqual(result["recurring"], ["b"])

    def test_ordered_pair_and_conjunction_answer_different_questions(self):
        g = report("1101", "0011", pairs=[["a", "b"], ["b", "a"]])
        ab, ba = [g["series"][k] for k in ("a+b", "b+a")]
        self.assertEqual(ab["supported_positions"], [4])
        self.assertEqual(ab["codes"], ba["codes"])
        self.assertEqual(ab["directed_transition"]["after"], [2])
        self.assertEqual(ab["directed_transition"]["conditional"], 1/2)
        self.assertEqual(ba["directed_transition"]["after"], [3])
        self.assertEqual(ba["directed_transition"]["conditional"], 1)
        self.assertIsNone(ab["transitions"]["11"]["conditional"])

    def test_overlap_and_return_keep_partial_localization(self):
        g = gallery("101?1", "1010x")
        g["rows"][0]["regions"] = {"a": ["upper"], "b": ["side"]}
        g["rows"][2]["regions"] = {"a": ["lower"]}
        data = dict(features=["a", "b"], galleries=[g])
        result = analyze(data, plan(pairs=[["a", "b"]]))["galleries"][0]
        pair = result["series"]["a+b"]
        self.assertEqual(pair["supported_positions"], [1, 3])
        self.assertEqual(pair["union"], dict(supported=3, possible=4,
                         supported_positions=[1, 3, 5], unresolved_positions=[4]))
        comparison, = result["return_cues"]
        self.assertEqual(comparison["positions"], [1, 3])
        self.assertEqual(comparison["reported_regions"], {
            "a": dict(earlier=["upper"], later=["lower"]), "b": dict(earlier=["side"], later=None)})

    def test_inclusive_intervals_and_empty_complement(self):
        g = report("1?01x", "10u1?", pairs=[["a", "b"]], intervals={"g": [[2, 4], [1, 5], [5, 5]]})
        for key, expected in (("a", (1, 2, 1, 2)), ("b", (1, 2, 1, 2)), ("a+b", (1, 1, 1, 2))):
            middle, whole, last = g["series"][key]["intervals"]
            self.assertEqual(middle["interval"], [2, 4])
            self.assertEqual(tuple(middle[side][field] for side in ("inside", "outside")
                                   for field in ("supported", "possible")), expected)
            self.assertEqual(middle["fraction_of_supported"], 0.5)
            self.assertEqual(whole["outside"]["n"], 0)
            self.assertIsNone(whole["outside"]["maximum"])
            self.assertIsNone(whole["inside_minus_outside_limits"])
            self.assertEqual(last["inside"]["n"], 1)
            self.assertEqual(last["outside"]["n"], 4)
        self.assertIsNone(report("0", intervals={"g": [[1, 1]]})["series"]["a"]["intervals"][0]
                          ["fraction_of_supported"])


class GalleryPassages(unittest.TestCase):
    def test_unknown_boundary_anchors_and_widths(self):
        s = report("11?00", windows=[1, 2, 3])["series"]["a"]
        full, adjacent, wider, large = s["boundaries"]["scans"]
        self.assertEqual(full["strongest"]["decrease"], [2, 3])
        self.assertEqual(adjacent["candidate_passages"], [])
        self.assertEqual(large["tested"], 0)
        self.assertEqual(large["comparable"], 0)
        self.assertEqual(s["boundaries"]["common_strongest"]["decrease"], [])
        for c in wider["candidate_passages"]:
            self.assertEqual([c["last_earlier"], c["first_later"]], [2, 4])
            self.assertEqual(c["unresolved"], [3])
            self.assertEqual(c["shift_limits"], [-1, -0.5])
            self.assertTrue(c["direction_holds"])
        self.assertEqual(s["sustained_changes_after"], [])

    def test_constant_and_unassessable_passages(self):
        g = report("1111", "x?uu")
        for key in ("a", "b"):
            self.assertTrue(all(not scan["candidate_passages"]
                                for scan in g["series"][key]["boundaries"]["scans"]))
        self.assertEqual(g["series"]["a"]["boundaries"]["comparable_scales"], 3)
        self.assertEqual(g["series"]["b"]["boundaries"]["comparable_scales"], 0)
        self.assertIsNone(g["series"]["b"]["boundaries"]["common_strongest"])
        self.assertEqual(g["series"]["b"]["counts"]["possible"], 4)
        self.assertIsNone(g["series"]["b"]["counts"]["resolved_share"])

    def test_stable_split_and_family_sensitivity(self):
        families = {"both": {"g": [[1, 2], [3, 4]]}, "one": {"g": [[1, 3]]}, "none": {}}
        s = report("0011", families=families)["series"]["a"]
        self.assertEqual(s["boundaries"]["common_strongest"]["increase"], [2])
        self.assertEqual(s["sustained_changes_after"], [2])
        full, narrow, wide = s["boundaries"]["scans"]
        for scan in (full, wide):
            risk = scan["candidate_passages"][0]["direction_at_risk_if_reopened"]
            self.assertEqual(risk["positions"], [])
            self.assertEqual(risk["family_numbers"], {"both": [1, 2], "one": [1], "none": []})
        self.assertEqual(narrow["candidate_passages"][0]["direction_at_risk_if_reopened"]
                         ["positions"], [2, 3])

    def test_exceptions_and_ties(self):
        s = report("01000111", windows=[4])["series"]["a"]
        c, = s["boundaries"]["scans"][1]["candidate_passages"]
        self.assertEqual((c["left"], c["right"]), ([1, 4], [5, 8]))
        self.assertEqual(c["exceptions"], [2, 5])
        self.assertEqual(c["resolved_shift"], 0.5)
        self.assertEqual(s["one_position_departures"], [2])
        self.assertEqual(s["sustained_changes_after"], [5])
        narrow = report("101010", limit=1)["series"]["a"]["boundaries"]["scans"][1]
        self.assertEqual(narrow["strongest"], dict(increase=[2, 4], decrease=[1, 3, 5]))
        self.assertEqual(len(narrow["candidate_passages"]), 1)
        self.assertEqual(narrow["omitted_details"], 4)

    def test_direction_and_withdrawal_against_all_small_completions(self):
        def shifts(codes, split):
            choices = ["01" if c == "?" else c for c in codes]
            return [seq[split:].count("1") / (len(seq) - split) - seq[:split].count("1") / split
                    for seq in product(*choices)]

        for seq in product("01?", repeat=4):
            s = report("".join(seq))["series"]["a"]
            for c in s["boundaries"]["scans"][0]["candidate_passages"]:
                split = c["split_after"]
                values = shifts(seq, split)
                self.assertEqual(c["shift_limits"], [min(values), max(values)])
                holds = min(values) > 0 or max(values) < 0
                self.assertEqual(c["direction_holds"], holds)
                risk = c["direction_at_risk_if_reopened"]
                if not holds:
                    self.assertIsNone(risk)
                    continue
                sensitive = []
                for i in range(4):
                    after = shifts(seq[:i] + ("?",) + seq[i+1:], split)
                    if min(after) <= 0 <= max(after):
                        sensitive.append(i + 1)
                self.assertEqual(risk["positions"], sensitive)


class GalleryCoverage(unittest.TestCase):
    def test_thirds_cover_each_position_once(self):
        for n in range(1, 12):
            g = report("1" * n)
            sizes = [t["n"] for t in g["thirds"]]
            self.assertLessEqual(max(sizes) - min(sizes), 1)
            self.assertEqual([i for t in g["thirds"] for i in t["contributing_positions"]],
                             list(range(1, n + 1)))
            self.assertEqual([c["supported"] for c in g["series"]["a"]["thirds"]], sizes)
        one = report("u", windows=[10])
        self.assertEqual([t["interval"] for t in one["thirds"]], [None, [1, 1], None])
        self.assertIsNone(one["thirds"][0]["by_occurrence"])
        self.assertIsNone(one["series"]["a"]["thirds"][0]["coverage"])
        self.assertIsNone(one["series"]["a"]["transitions"]["11"]["share"])
        self.assertEqual(one["adjacent_cues"], [])

    def test_cue_distribution_and_similarity_exclude_derived_pairs(self):
        g = report("110x", "1000", pairs=[["a", "b"]])
        mix = g["undivided"]
        self.assertEqual(mix["occurrences"], 3)
        self.assertEqual(mix["contributing_positions"], [1, 2])
        self.assertEqual(mix["unresolved_cells"], 1)
        self.assertEqual(mix["by_occurrence"]["shares"], {"a": 2/3, "b": 1/3})
        self.assertEqual(mix["equal_position"]["shares"], {"a": 3/4, "b": 1/4})
        first, second, last = g["adjacent_cues"]
        self.assertEqual(first["jaccard"], 0.5)
        self.assertEqual(second["jaccard"], 0)
        self.assertIsNone(last["jaccard"])
        self.assertEqual(last["assessed"], 1)
        self.assertEqual(last["unresolved"], ["a"])

    def test_separate_galleries_pure_and_json_safe(self):
        data = dict(features=["a", "b"], galleries=[gallery("1", name="z"), gallery("01")])
        spec = plan(intervals={"g": [[1, 1]]})
        before = deepcopy((data, spec))
        result = analyze(data, spec)
        self.assertEqual(before, (data, spec))
        self.assertEqual(result, analyze(data, spec))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result["order"], "published_gallery")
        first, last = result["galleries"]
        self.assertEqual([first["id"], last["id"]], ["z", "g"])
        self.assertEqual(first["series"]["a"]["intervals"], [])
        self.assertEqual(last["series"]["a"]["returns"], [])
        self.assertEqual(last["series"]["a"]["supported_positions"], [2])

    def test_tie_heavy_gallery_bounds_details_but_keeps_every_split(self):
        n = 147
        features = [f"cue{i}" for i in range(24)]
        g = gallery("0" * n)
        for row in g["rows"]:
            row["tests"] = {k: str((j + row["number"]) % 2) for j, k in enumerate(features)}
        data = dict(features=features, galleries=[g])
        result = analyze(data, plan(windows=[1, 3, 5], limit=3, pairs=[features[:2]]))
        # Alternation ties every split in each odd-width local scan.
        for key in features:
            scans = result["galleries"][0]["series"][key]["boundaries"]["scans"]
            for scan in scans[1:]:
                self.assertEqual(scan["tested"], n - 2 * scan["width"] + 1)
                self.assertEqual(sum(map(len, scan["strongest"].values())), scan["tested"])
                self.assertEqual(len(scan["candidate_passages"]), 3)
                self.assertEqual(scan["omitted_details"], scan["tested"] - 3)
        self.assertLess(len(json.dumps(result, allow_nan=False)), 2_000_000)

    def test_reject_missing_evidence_and_invalid_coordinates(self):
        data = dict(features=["a", "b"], galleries=[gallery("11")])
        for spec in (plan(windows=[0]), plan(windows=[True]), plan(limit=-1), plan(windows=[1, 1]),
                     plan(intervals={"other": [[1, 2]]}),
                     plan(intervals={"g": [[2, 1]]}), plan(intervals={"g": [[1, 3]]}),
                     plan(pairs=[["a", "c"]])):
            with self.assertRaises(ValueError):
                analyze(data, spec)
        for bad in (gallery(""), gallery("1!")):
            with self.assertRaises(ValueError):
                analyze(dict(data, galleries=[bad]), plan())
        data["galleries"][0]["rows"][1]["number"] = 3
        with self.assertRaises(ValueError):
            analyze(data, plan())
        del data["galleries"][0]["rows"][0]["tests"]["a"]
        data["galleries"][0]["rows"][1]["number"] = 2
        with self.assertRaises(ValueError):
            analyze(data, plan())
