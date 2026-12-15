"""Synthetic evidence checks for the read-only photograph regional pass."""

from copy import deepcopy
import json
import unittest

from runway_core.photo.regions import REGIONS, analyze
from runway_core.visual.adapters import digest


def _fixture():
    definitions = {"arc": "Visible curved mark", "ridge": "Raised parallel lines"}
    ref = dict(gallery="sample", number=1, sha256="a" * 64)
    row = dict(source="frame", number=1, sha256=ref["sha256"], lower="unknown",
               tests={"arc": "1", "ridge": "1"}, regions={}, conflicts=[])
    packet = dict(version=1, features=list(definitions), definitions=definitions,
                  galleries=[dict(id="sample", rows=[row])])
    cue = "A short curve crosses the visible shoulder."
    note = dict(ref, tests={"arc": "1"}, marks={"line": cue})
    placements = {
        "arc": dict(regions=["shoulder"], domain="marks", refs=["marks.line"],
                    notes_sha256=digest({"marks.line": cue})),
        "ridge": dict(regions=["wrist", "sleeve"],
                      still_cue="Parallel ridges extend down the sleeve to the wrist."),
    }
    locations = dict(version="regions-v1", definitions_sha256=digest(definitions),
                     rows=[dict(ref, placements=placements)])
    return packet, dict(notes={ref["sha256"]: {"marks": note}}, locations=locations)


class RegionalPass(unittest.TestCase):
    def setUp(self):
        self.packet, self.context = _fixture()
        self.raw = self.packet["galleries"][0]["rows"][0]
        self.sidecar = self.context["locations"]
        self.record = self.sidecar["rows"][0]
        self.claims = self.record["placements"]
        self.note = self.context["notes"][self.raw["sha256"]]["marks"]

    def test_repeatable_detached_and_json_safe(self):
        before = deepcopy((self.packet, self.context))
        result = analyze(self.packet, self.context)
        self.assertEqual(before, (self.packet, self.context))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result, analyze(self.packet, self.context))
        row = result["rows"][0]
        self.assertEqual(row["regions"], {"arc": ["shoulder"], "ridge": ["sleeve", "wrist"]})
        self.assertEqual(row["evidence"]["arc"]["excerpts"]["marks.line"],
                         self.note["marks"]["line"])
        self.assertEqual(row["evidence"]["ridge"]["still_cue"], self.claims["ridge"]["still_cue"])
        self.assertEqual(result["coverage"]["sample"]["features"]["ridge"]["located"], 1)
        row["regions"]["arc"].append("waist")
        row["tests"]["arc"] = "u"
        result["vocabulary"].clear()
        self.assertEqual(before, (self.packet, self.context))
        self.assertIn("shoulder", REGIONS)

    def test_missing_labels_are_gaps_even_with_descriptive_notes(self):
        self.packet["definitions"]["arc"] = "Curve on the shoulder"
        for missing in (None, {}, []):
            self.context["locations"] = missing
            result = analyze(self.packet, self.context)
            self.assertEqual(result["rows"][0]["regions"], {})
            self.assertEqual(result["rows"][0]["unresolved"]["arc"]["reason"], "unlocated")
            counts = result["coverage"]["sample"]["features"]["arc"]
            self.assertEqual((counts["positive"], counts["unlocated"]), (1, 1))

    def test_operator_marks_and_unfamiliar_vocabulary(self):
        self.raw["regions"] = {"arc": ["whole", "unspecified"], "ridge": ["hand", "between"]}
        self.packet.pop("definitions")
        row = analyze(self.packet, {})["rows"][0]
        self.assertEqual(row["regions"], {"ridge": ["hand"]})
        self.assertEqual(row["evidence"]["ridge"]["packet_regions"], ["hand"])
        self.assertEqual(row["unsupported_labels"]["ridge"], ["between"])
        self.assertEqual(row["unresolved"]["arc"]["reason"], "unlocated")

    def test_partial_lists_add_anchors_and_preserve_basis(self):
        self.raw["regions"] = {"ridge": ["wrist", "torso"]}
        row = analyze(self.packet, self.context)["rows"][0]
        self.assertEqual(row["regions"]["ridge"], ["sleeve", "torso", "wrist"])
        self.assertEqual(row["evidence"]["ridge"]["packet_regions"], ["torso", "wrist"])
        self.assertEqual(row["evidence"]["ridge"]["annotated_regions"], ["sleeve", "wrist"])

    def test_order_and_complete_roster_when_annotation_rows_reordered(self):
        other = dict(self.raw, sha256="b" * 64, tests={"arc": "u", "ridge": "0"})
        self.packet["galleries"].append(dict(id="new", rows=[other]))
        self.sidecar["rows"].insert(0, dict(self.record, gallery="new",
                                           sha256=other["sha256"], placements={}))
        result = analyze(self.packet, self.context)
        self.assertEqual([(r["gallery"], r["number"], r["sha256"]) for r in result["rows"]],
                         [("sample", 1, self.raw["sha256"]), ("new", 1, other["sha256"])])
        self.assertFalse(result["rows"][1]["regions"])
        self.assertEqual(result["coverage"]["new"]["features"]["ridge"]["negative"], 1)
        self.sidecar["rows"][0] = self.record
        with self.assertRaises(ValueError):
            analyze(self.packet, self.context)

    def test_reopen_disputes_including_previously_negative(self):
        self.raw["regions"] = {"arc": ["shoulder"]}
        self.raw["conflicts"] = ["arc", "ridge"]
        self.raw["tests"]["ridge"] = "0"
        result = analyze(self.packet, self.context)
        row = result["rows"][0]
        self.assertEqual(row["regions"], {})
        self.assertEqual(row["evidence"], {})
        self.assertEqual(row["unresolved"]["arc"]["reason"], "disputed")
        self.assertEqual(row["unresolved"]["ridge"]["code"], "0")
        self.assertEqual(result["coverage"]["sample"]["features"]["ridge"]["negative"], 0)

    def test_annotations_cannot_upgrade_unknown_states(self):
        for code, reason in (("?", "uncertain"), ("u", "unexamined"), ("x", "insufficient")):
            self.raw["tests"]["arc"] = code
            result = analyze(self.packet, self.context)
            row = result["rows"][0]
            self.assertNotIn("arc", row["regions"])
            self.assertEqual(row["unresolved"]["arc"], dict(reason=reason, code=code, withheld=True))
            self.assertEqual(result["coverage"]["sample"]["features"]["arc"][reason], 1)
        self.raw["tests"]["arc"] = "0"
        with self.assertRaises(ValueError):
            analyze(self.packet, self.context)

    def test_still_cue_can_stand_alone(self):
        del self.claims["arc"]
        self.context["notes"] = {}
        row = analyze(self.packet, self.context)["rows"][0]
        self.assertEqual(row["regions"], {"ridge": ["sleeve", "wrist"]})
        self.assertEqual(row["unresolved"]["arc"]["reason"], "unlocated")

    def test_stale_identity_and_definitions(self):
        for field, bad in (("gallery", "other"), ("number", True), ("number", 2),
                           ("sha256", "f" * 64)):
            for source in (self.record, self.note):
                with self.subTest(field=field, value=bad):
                    original = source[field]
                    source[field] = bad
                    with self.assertRaises(ValueError):
                        analyze(self.packet, self.context)
                    source[field] = original
        self.packet["definitions"]["arc"] = "New question"
        with self.assertRaises(ValueError):
            analyze(self.packet, self.context)

    def test_invalid_annotation_document(self):
        for change in (dict(version="unknown"), dict(rows=[]), dict(rows=[None]),
                       dict(rows=[dict(self.record, placements={"extra": {}})])):
            with self.assertRaises(ValueError):
                analyze(self.packet, dict(self.context, locations=dict(self.sidecar, **change)))
        with self.assertRaises(ValueError):
            analyze({}, {})

    def test_invalid_annotation_labels(self):
        for regions in ("torso", [], ["whole"], ["wrist", "wrist"], ["unknown"], [False]):
            self.claims["ridge"]["regions"] = regions
            with self.assertRaises(ValueError):
                analyze(self.packet, self.context)

    def test_invalid_or_missing_cues(self):
        for claim in (dict(regions=["foot"]), dict(regions=["foot"], still_cue=" "),
                      dict(regions=["foot"], domain="marks", refs=["marks.line"]),
                      dict(self.claims["arc"], refs=["missing"]),
                      dict(self.claims["arc"], refs=["tests.arc"], notes_sha256=digest({"tests.arc": "1"}))):
            self.claims["arc"] = claim
            with self.assertRaises(ValueError):
                analyze(self.packet, self.context)

    def test_changed_or_unavailable_description(self):
        for notes in ({}, None, {"a" * 64: {"marks": dict(self.note, tests={"arc": "?"})}},
                      {"a" * 64: {"marks": dict(self.note, marks={"line": "Different cue"})}}):
            with self.assertRaises(ValueError):
                analyze(self.packet, dict(self.context, notes=notes))
