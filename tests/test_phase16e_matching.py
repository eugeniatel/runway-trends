"""Synthetic correspondence, alternatives and uncertainty checks for the photo workflow."""

from copy import deepcopy
import hashlib
import json
import unittest

from runway_core.gallery import families, inputs
from runway_core.photo.matching import analyze
from runway_core.visual.adapters import digest


def _component(kind, features, *sites, key=None):
    part = dict(kind=kind, features=list(features), regions=list(sites), cue="Visible " + kind)
    if key:
        part["id"] = key
    return part


def _fixture(codes, groups=None, other=()):
    names = list("abcdef"[:len(codes[0])])
    packet = dict(version=1, features=names, definitions={f: "Visible " + f for f in names},
                  galleries=[])
    parts, placed = [], []
    for name, labels in (("east", codes), ("west", other)):
        if not labels:
            continue
        rows = []
        for number, states in enumerate(labels, 1):
            source = name + str(number)
            key = hashlib.sha256(source.encode()).hexdigest()
            tests = dict(zip(names, states))
            ref = dict(gallery=name, number=number, sha256=key)
            rows.append(dict(number=number, sha256=key, source=source, lower="unspecified",
                             tests=tests, conflicts=[], regions={}))
            parts.append(dict(ref, components=[], relations=[]))
            placed.append(dict(ref, regions={f: ["waist"] for f in names if tests[f] == "1"}))
        packet["galleries"].append(dict(id=name, rows=rows))
    plan = {"families": {"trial": {"east": groups}}} if groups else {}
    context = dict(components=dict(rows=parts), regions=dict(rows=placed), plan=plan)
    _refresh(packet, context)
    return packet, context


def _refresh(packet, context):
    data, _ = inputs.normalize(packet)
    plan = context["plan"] = inputs.normalize_plan(context["plan"], data)
    context["baseline"] = dict(families=families.analyze(data, plan))


def _note(packet, context, a=1, b=2, reading="configuration"):
    notes = context.setdefault("matches", dict(version="matches-v1", comparisons=[],
                                              definitions_sha256=digest(packet["definitions"])))
    rows = packet["galleries"][0]["rows"]
    row = dict(gallery="east", positions=[a, b], sha256=[rows[n-1]["sha256"] for n in (a, b)],
               scope="Square edge and offset fold", reading=reading,
               support="The fold crosses below two tabs.", challenge="The visible width differs.",
               uncertainty="Check whether the tabs are pinned.")
    notes["comparisons"].append(row)
    return row


def _pair(packet, context):
    return analyze(packet, context)["galleries"][0]["comparisons"][0]


def _group(packet, context):
    return analyze(packet, context)["galleries"][0]["scenarios"]["trial"]["groups"][0]


class MatchingTests(unittest.TestCase):
    def test_full_scope_without_plan_or_notes(self):
        packet, context = _fixture(["111", "111", "000"], other=["uuu", "xxx"])
        before = deepcopy((packet, context))
        first = analyze(packet, context)
        self.assertEqual(first, json.loads(json.dumps(first, allow_nan=False)))
        self.assertEqual(first, analyze(packet, context))
        self.assertEqual(before, (packet, context))
        self.assertEqual(first["totals"], dict(positions=5, pairs=4, annotated=0,
                                              annotated_positions=0, candidates=1))
        self.assertEqual(first["galleries"][0]["scenarios"], {})
        self.assertEqual(first["galleries"][1]["screens"], {"insufficient": 1})
        self.assertEqual(first["galleries"][0]["comparisons"][0]["repeat"], "same_recorded_anchors")

    def test_singleton_is_still_retained(self):
        packet, context = _fixture(["ux?"])
        result = analyze(packet, context)["galleries"][0]
        self.assertEqual(result["evidence"][0]["states"], {"a": "u", "b": "x", "c": "?"})
        self.assertEqual(result["comparisons"], [])

    def test_withheld_dispute_and_unknowns(self):
        packet, context = _fixture(["11ux?", "11001", "00000"])
        packet["galleries"][0]["rows"][0]["conflicts"] = ["a"]
        _refresh(packet, context)
        context["components"]["rows"][0]["components"] = [_component("panel", "ac", "waist")]
        gallery = analyze(packet, context)["galleries"][0]
        first, pair = gallery["evidence"][0], gallery["comparisons"][0]
        self.assertEqual(first["tests"]["a"], "1")
        self.assertEqual(first["states"]["a"], "?")
        self.assertEqual(first["components"][0]["withheld"], ["a", "c"])
        self.assertNotIn("a", first["regions"])
        self.assertEqual(pair["unresolved"], ["a", "c", "d", "e"])
        self.assertEqual(pair["shared"], ["b"])
        self.assertEqual(pair["screen"], "insufficient")
        self.assertEqual(pair["changed"], [])

    def test_unseen_or_absent_locations_are_not_negative(self):
        packet, context = _fixture(["11", "11", "00"])
        context["regions"]["rows"][0]["regions"] = {"a": ["whole", "unspecified"]}
        pair = _pair(packet, context)
        self.assertEqual(pair["challenges"], {})
        self.assertEqual(pair["unplaced"], ["a", "b"])
        self.assertEqual(pair["repeat"], "binary_repeat_only")
        self.assertEqual(pair["screen"], "limited")

    def test_absence_and_one_cue_cannot_give_repeat_support(self):
        packet, context = _fixture(["00", "00"])
        pair = _pair(packet, context)
        self.assertIsNone(pair["conservative_overlap"])
        self.assertEqual(pair["repeat"], "insufficient")
        packet, context = _fixture(["10", "10", "00"])
        for r in context["components"]["rows"][:2]:
            r["components"] = [_component("edge", "a", "hip", "waist"),
                               _component("band", "a", "hip")]
        pair = _pair(packet, context)
        self.assertEqual(pair["aligned"], ["a"])
        self.assertEqual(pair["screen"], "limited")

    def test_widespread_cue_and_conservative_overlap(self):
        self.assertEqual(_pair(*_fixture(["11", "11"]))["screen"], "common_only")
        pair = _pair(*_fixture(["11111", "11000", "00000"]))
        self.assertEqual(pair["screen"], "limited")
        self.assertEqual(pair["conservative_overlap"], 0.4)
        self.assertEqual(pair["changed"], ["c", "d", "e"])

    def test_region_and_component_correspondence(self):
        packet, context = _fixture(["11", "11", "00"])
        for row in context["components"]["rows"][:2]:
            row["components"].append(_component("panel", "a", "torso", "waist"))
        context["regions"]["rows"][0]["regions"].pop("a")
        pair = _pair(packet, context)
        self.assertEqual(pair["components"], {"a": {"panel": ["torso", "waist"]}})
        self.assertEqual(pair["regions"], {"b": ["waist"]})
        self.assertEqual(pair["screen"], "candidate")
        self.assertEqual(pair["repeat"], "binary_repeat_only")
        freq = analyze(packet, context)["galleries"][0]["anchor_frequency"]
        self.assertIn(dict(feature="a", kind="panel", region=None, positions=2), freq)

    def test_component_and_region_challenges_survive_broad_agreement(self):
        packet, context = _fixture(["111", "111", "000"])
        parts = context["components"]["rows"]
        parts[0]["components"] = [_component("band", "ab", "neck")]
        parts[1]["components"] = [_component("panel", "b", "neck"),
                                  _component("band", "a", "wrist")]
        context["regions"]["rows"][0]["regions"]["c"] = ["foot"]
        pair = _pair(packet, context)
        self.assertEqual(pair["prior"], "profile_repeat")
        self.assertEqual(pair["repeat"], "placement_challenge")
        self.assertEqual(pair["challenges"]["a"]["displaced_kinds"], ["band"])
        self.assertTrue(pair["challenges"]["b"]["different_parts"])
        self.assertTrue(pair["challenges"]["c"]["disjoint_regions"])
        self.assertEqual(pair["aligned"], [])

    def test_directed_layout_keeps_local_roles(self):
        packet, context = _fixture(["11", "11", "00"])
        parts = context["components"]["rows"]
        for i, row in enumerate(parts[:2]):
            first, second = "edge" + str(i), "insert" + str(i)
            row["components"] = [_component("band", "", "neck", key=first),
                                 _component("panel", "b", "neck", key=second)]
            row["relations"] = [dict(subject=first, target=second, kind="borders",
                                     features=[], regions=["neck"], cue="Band borders panel")]
        key = ["band", "borders", "panel", "neck"]
        self.assertIn(key, _pair(packet, context)["layout"])
        parts[1]["relations"][0].update(subject="insert1", target="edge1")
        self.assertNotIn(key, _pair(packet, context)["layout"])
        parts[1]["relations"][0]["subject"] = "unknown"
        with self.assertRaises(ValueError):
            analyze(packet, context)

    def test_same_kind_does_not_assemble_a_component_across_nodes(self):
        packet, context = _fixture(["11", "11", "00"])
        first, second = context["components"]["rows"][:2]
        first["components"] = [_component("panel", "ab", "waist")]
        second["components"] = [_component("panel", "a", "waist"),
                                _component("panel", "b", "waist")]
        pair = _pair(packet, context)
        self.assertEqual(pair["bundles"], {"different": True, "shared": []})
        self.assertEqual(pair["repeat"], "binary_repeat_only")
        second["components"] = [_component("panel", "ba", "waist")]
        pair = _pair(packet, context)
        self.assertEqual(pair["bundles"]["shared"][0]["features"], ["a", "b"])
        self.assertEqual(pair["repeat"], "same_recorded_anchors")

    def test_endpoint_gap_and_no_chaining(self):
        packet, context = _fixture(["11", "11", "11", "00"], [[1, 2, 3]])
        for row, sites in zip(context["regions"]["rows"], [["hip"], ["hip", "waist"], ["waist"]]):
            row["regions"] = {"a": sites, "b": sites}
        _note(packet, context, 1, 2)
        _note(packet, context, 2, 3)
        group = _group(packet, context)
        self.assertEqual(group["visual_summary"], "incomplete")
        self.assertEqual(group["unresolved_links"], [[1, 3]])
        self.assertFalse(group["all_links_and_core_pass"])
        self.assertEqual(group["unit_change_if_split"], 2)
        self.assertEqual(group["core"]["aligned"], [])

    def test_all_pairs_can_pass_without_common_core(self):
        packet, context = _fixture(["11", "11", "11", "00"], [[3, 2, 1]])
        sites = [["neck", "face"], ["neck", "torso"], ["torso", "face"]]
        for row, pair in zip(context["regions"]["rows"], sites):
            row["regions"] = {"a": pair, "b": pair}
        group = _group(packet, context)
        self.assertEqual(group["unresolved_links"], [])
        self.assertFalse(group["all_links_and_core_pass"])
        self.assertEqual(group["core"]["aligned"], [])

    def test_all_outside_ties_and_negative_visual_evidence(self):
        packet, context = _fixture(["11", "11", "11", "11", "00"], [[1, 2]])
        _note(packet, context, reading="contradiction")
        _note(packet, context, 1, 3, "broader_only")
        group = _group(packet, context)
        self.assertEqual(group["outside"][0]["pairs"], [[1, 3], [1, 4]])
        self.assertTrue(group["outside"][0]["challenges"])
        self.assertEqual(group["visual_summary"], "contradiction")
        self.assertEqual(group["visual_alternatives"], [[1, 3]])
        self.assertTrue(group["all_links_and_core_pass"])
        self.assertIn("check_visual_scope", group["review_flags"])
        self.assertIn("competing_placement", group["review_flags"])
        self.assertEqual(_pair(packet, context)["visual"]["challenge"], "The visible width differs.")

    def test_scopes_do_not_merge(self):
        packet, context = _fixture(["11", "11", "11"], [[1, 2, 3]])
        _note(packet, context, 1, 2)
        _note(packet, context, 1, 3)
        _note(packet, context, 2, 3)["scope"] = "Front pocket"
        self.assertEqual(_group(packet, context)["visual_summary"], "different_scopes")

    def test_invalid_comparisons(self):
        for field, value in (("gallery", "west"), ("sha256", ["a", "b"]),
                             ("positions", [1, 1]), ("positions", [True, 2]),
                             ("positions", [2, 1]), ("positions", [1, 3]),
                             ("support", ""), ("challenge", None), ("uncertainty", "  "),
                             ("reading", "confirmed"), ("owner", "fixed")):
            with self.subTest(field=field, value=value):
                packet, context = _fixture(["11", "11"], other=["11", "11"])
                _note(packet, context)[field] = value
                with self.assertRaises(ValueError):
                    analyze(packet, context)

    def test_stale_definitions_and_duplicate_notes(self):
        packet, context = _fixture(["11", "11"])
        _note(packet, context)
        _note(packet, context)
        with self.assertRaises(ValueError):
            analyze(packet, context)
        context["matches"]["comparisons"].pop()
        packet["definitions"]["a"] = "A different question"
        with self.assertRaises(ValueError):
            analyze(packet, context)

    def test_stale_baseline_and_missing_or_wrong_streams(self):
        for stage in ("components", "regions"):
            for action in ("missing", "stale", "extra", "swapped", "bool", "unknown"):
                with self.subTest(stage=stage, action=action):
                    packet, context = _fixture(["11", "11"])
                    rows = context[stage]["rows"]
                    if action == "missing":
                        rows.pop()
                    elif action == "stale":
                        rows[1]["sha256"] = rows[0]["sha256"]
                    elif action == "extra":
                        rows.append(rows[0])
                    elif action == "swapped":
                        rows.reverse()
                    elif action == "bool":
                        rows[0]["number"] = True
                    elif stage == "components":
                        rows[0]["components"] = [_component("band", "z", "head")]
                    else:
                        rows[0]["regions"]["z"] = ["head"]
                    with self.assertRaises(ValueError):
                        analyze(packet, context)
        packet, context = _fixture(["11", "11"])
        packet["galleries"][0]["rows"][0]["tests"]["a"] = "?"
        with self.assertRaises(ValueError):
            analyze(packet, context)
