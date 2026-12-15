"""Synthetic, in-memory evidence for the still component drafts."""

from copy import deepcopy
import json
import unittest

from runway_core.photo.components import analyze
from runway_core.visual.adapters import digest


def packet(**tests):
    row = dict(number=1, sha256="a" * 64, source="still", lower="unexamined",
               tests=tests, conflicts=[], regions={})
    return dict(version=1, features=list(tests),
                definitions={k: "Synthetic question for " + k for k in tests},
                galleries=[dict(id="fixture", rows=[row])])


def source(data):
    return data["galleries"][0]["rows"][0]


def ref(data):
    return dict(gallery="fixture", number=1, sha256=source(data)["sha256"])


def notes(data, domain, **details):
    item = dict(ref(data), tests=dict(source(data)["tests"]), **details)
    return {"notes": {item["sha256"]: {domain: item}}}


def first(data, context=None):
    return analyze(data, {} if context is None else context)["rows"][0]


def by_id(row):
    return {c["id"]: c for c in row["components"]}


def parts(data):
    piece = dict(id="bib", kind="bib_form", domain="visible_form", features=[],
                 cue="White rectangle below collar", regions=["torso"])
    edge = dict(subject="jacket_form", target="bib", kind="frames",
                features=["open_front"], regions=["torso"],
                cue="Two dark edges flank the rectangle")
    reading = dict(ref(data), components=[piece], relations=[edge],
                   alternative="May be an insert", seek="Check attachment at shoulder")
    return dict(parts=dict(version="parts-v1", definitions_sha256=digest(data["definitions"]),
                           rows=[reading]))


class ComponentTests(unittest.TestCase):

    def test_all_positions_preserve_order_even_if_unexamined(self):
        data = packet(custom="u", new="u")
        second = dict(deepcopy(source(data)), number=2, sha256="b" * 64)
        data["galleries"][0]["rows"].append(second)
        third = dict(deepcopy(source(data)), sha256="c" * 64)
        data["galleries"].append(dict(id="another", rows=[third]))
        rows = analyze(data, {})["rows"]
        self.assertEqual([(r["gallery"], r["number"], r["sha256"]) for r in rows],
                         [("fixture", 1, "a" * 64), ("fixture", 2, "b" * 64),
                          ("another", 1, "c" * 64)])
        for row in rows:
            self.assertEqual(row["components"], [])
            self.assertEqual(row["relations"], [])
            self.assertEqual(row["gaps"], {"custom": "u", "new": "u"})

    def test_generic_positives_do_not_manufacture_an_owner(self):
        data = packet(stripe="1", bag_like="1", eye_extension="1")
        source(data)["regions"] = dict(stripe=["sleeve", "unspecified", "whole", "other"])
        row = first(data)
        self.assertFalse(row["components"])
        self.assertEqual(row["unassigned"], [dict(feature="stripe", regions=["sleeve"]),
                                            dict(feature="bag_like", regions=[]),
                                            dict(feature="eye_extension", regions=[])])

    def test_shared_form_question_without_notes(self):
        data = packet(jacket_form="1", lower_flare="1", waist_shape="1")
        source(data)["regions"] = {"jacket_form": ["sleeve", "torso"]}
        row = first(data)
        self.assertEqual(row["descriptions"], {})
        self.assertEqual([c["kind"] for c in row["components"]], ["jacket_form"])
        form = row["components"][0]
        self.assertEqual(form["features"], ["jacket_form"])
        self.assertEqual(form["regions"], ["sleeve", "torso"])
        self.assertEqual(form["basis"], "tests.jacket_form")
        self.assertIsNone(form["owner"])
        self.assertEqual([u["feature"] for u in row["unassigned"]], ["lower_flare", "waist_shape"])

    def test_reopen_conflicting_readings_preserve_raw_codes(self):
        data = packet(jacket_form="1", bag="0", eyewear="?", head_cover="x", open_front="u")
        source(data)["conflicts"] = ["jacket_form", "bag"]
        source(data)["regions"]["jacket_form"] = ["torso"]
        row = first(data)
        self.assertEqual(row["tests"], source(data)["tests"])
        self.assertEqual(row["gaps"], dict(jacket_form="?", bag="?", eyewear="?",
                                           head_cover="x", open_front="u"))
        self.assertFalse(row["components"] or row["relations"] or row["unassigned"])

    def test_negative_or_ambiguous_prose_cannot_create_forms(self):
        data = packet(jacket_form="?", trouser_form="0", long_outer="x")
        message = "Possibly a jacket or long coat. No clear trouser or bag."
        inputs = notes(data, "garments", upper=message, lower="unexamined")
        row = first(data, inputs)
        self.assertEqual(row["descriptions"]["garments"]["upper"], message)
        self.assertEqual(row["states"]["trouser_form"], "0")
        self.assertNotIn("trouser_form", row["gaps"])
        self.assertEqual(row["components"], [])

    def test_plain_lower_silhouette_does_not_prove_division(self):
        data = packet(trouser_form="?", jacket_form="0")
        source(data)["lower"] = "trouser"
        lower = by_id(first(data))["lower"]
        self.assertEqual(lower["features"], [])
        self.assertEqual(lower["kind"], "long_leg_silhouette")
        source(data)["lower"] = "skirt/dress"
        self.assertEqual(by_id(first(data))["lower"]["kind"], "skirt_like")

    def test_apparent_lower_overlay_does_not_count_independent_items(self):
        data = packet(trouser_form="1", long_outer="?")
        source(data)["lower"] = "layered"
        inputs = notes(data, "garments", lower="layered", base="Split apron over two long legs")
        row = first(data, inputs)
        self.assertEqual(set(by_id(row)), {"overlay", "trouser_form"})
        self.assertTrue(all(c["owner"] is None for c in row["components"]))
        self.assertEqual(row["relations"][0]["target"], "trouser_form")
        self.assertEqual(row["relations"][0]["subject"], "overlay")
        self.assertEqual(row["gaps"], {"long_outer": "?"})

    def test_no_merging_unnamed_pairs_under_one_garment(self):
        data = packet(jacket_form="1", open_front="1", torso_layers="1", extended_shirt="1")
        row = first(data)
        self.assertEqual([r["kind"] for r in row["relations"]],
                         ["overlaps", "frames", "extends_below"])
        participants = [r[k] for r in row["relations"] for k in ("subject", "target")]
        self.assertNotIn("jacket_form", participants)
        self.assertEqual(len(set(participants)), len(participants))
        for p in participants:
            self.assertEqual(by_id(row)[p]["domain"], "apparent_layer")

    def test_accessory_and_garment_cues_remain_scoped(self):
        data = packet(jacket_form="1", boot_form="1", bag="1")
        a = notes(data, "accessories", cue="Suspended red case",
                  footwear=dict(upper_ankle="Dark rising shaft"))
        g = notes(data, "garments", lower="unexamined", upper="Pale short button front")
        a["notes"]["a" * 64].update(g["notes"]["a" * 64])
        nodes = by_id(first(data, a))
        self.assertEqual(nodes["jacket_form"]["cue"], "Pale short button front")
        self.assertEqual(nodes["container"]["cue"], "Suspended red case")
        self.assertEqual(nodes["boot_form"]["cue"], "Dark rising shaft")
        self.assertEqual({v["domain"] for v in nodes.values()}, {"garment", "footwear", "accessory"})

    def test_image_side_evidence_never_completes_a_pair(self):
        data = packet(ear_ornament="1", eyewear="0")
        inputs = notes(data, "accessories", ears=dict(L="x", R="1", detail="Disc at right"),
                       hands_waist=dict(glove_L="1", glove_R="?", detail="Dark fingers at left"))
        nodes = by_id(first(data, inputs))
        sides = nodes["ear_ornament"]["sides"]
        self.assertEqual(sides["orientation"], "image")
        self.assertEqual(sides["pattern"], "unresolved")
        self.assertEqual(sides["sides"]["left"], "not_observable")
        self.assertEqual(nodes["hand_cover"]["sides"]["sides"]["right"], "indeterminate")

    def test_front_and_rear_feet_are_not_converted_to_sides(self):
        data = packet(boot_form="x", bag="0")
        feet = dict(front="Pointed", rear="Obscured")
        inputs = notes(data, "accessories", footwear=dict(toe=feet))
        row = first(data, inputs)
        self.assertEqual(row["descriptions"]["accessories"]["footwear"]["toe"], feet)
        self.assertFalse(row["components"])
        feet["R"] = "Unclear"
        with self.assertRaises(ValueError):
            first(data, inputs)

    def test_negative_ear_question_requires_both_sides(self):
        data = packet(ear_ornament="0", eyewear="0")
        inputs = notes(data, "accessories", ears=dict(L="0", R="x", detail="One ear visible"))
        with self.assertRaises(ValueError):
            first(data, inputs)

    def test_bag_minimum_and_contacts_are_separate_from_body_placement(self):
        data = packet(bag="1", multiple_containers="1")
        inputs = notes(data, "accessories", cue="Several bodies and a gripped strap",
                       carry=dict(forms=3, arrangements=1, side="right", support="hand+shoulder"))
        row = first(data, inputs)
        bag = by_id(row)["container"]
        self.assertEqual(bag["minimum_forms"], 3)
        self.assertEqual(bag["regions"], [])
        self.assertEqual([r["target"] for r in row["relations"]], ["body.hand", "body.shoulder"])
        self.assertTrue(all(r["kind"] == "carry_path" for r in row["relations"]))

    def test_no_bag_from_a_path_or_supplement(self):
        data = packet(bag="?", multiple_containers="0")
        inputs = notes(data, "accessories", cue="Possible strap",
                       carry=dict(forms=None, arrangements=None, side="left", support="hand"))
        inputs["notes"]["a" * 64]["integrated"] = {"supplement": {"bag": "1"}}
        row = first(data, inputs)
        self.assertFalse(row["components"] or row["relations"])
        self.assertNotIn("supplement", json.dumps(row))

    def test_hidden_or_inferred_contacts_stay_open(self):
        data = packet(bag="1", multiple_containers="x")
        for support in ("inferred hand", "hidden", "shoulder path", "possible hand+shoulder", None):
            inputs = notes(data, "accessories", cue="Distinct side body",
                           carry=dict(forms=1, arrangements=1, side="left", support=support))
            self.assertFalse(first(data, inputs)["relations"])

    def test_explicit_local_relationship_and_immutable_replay(self):
        data = packet(jacket_form="1", open_front="1")
        context = parts(data)
        before = deepcopy((data, context))
        result = analyze(data, context)
        replay = analyze(data, context)
        self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), replay)
        row = result["rows"][0]
        self.assertEqual(set(by_id(row)), {"jacket_form", "bib"})
        self.assertEqual(row["closer_check"]["alternative"], "May be an insert")
        self.assertEqual(row["relations"][0]["basis"], "parts")
        self.assertEqual(by_id(row)["bib"]["features"], ["open_front"])
        row["components"][1]["features"].append("edit")
        self.assertEqual((data, context), before)
        self.assertNotEqual(result, replay)

    def test_annotations_cannot_resolve_disagreements(self):
        data = packet(jacket_form="1", open_front="1")
        source(data)["conflicts"] = ["open_front"]
        with self.assertRaises(ValueError):
            first(data, parts(data))

    def test_annotations_reject_stale_or_unusable_links(self):
        data = packet(jacket_form="1", open_front="1")
        for wrong in (dict(target="missing"), dict(subject="bib"), dict(kind="sewn_to"),
                      dict(features=["unlisted"]), dict(regions=["whole"]), dict(cue="")):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                context = parts(data)
                context["parts"]["rows"][0]["relations"][0].update(wrong)
                first(data, context)
        for wrong in (dict(sha256="b"*64), dict(gallery="other"), dict(number=True)):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                context = parts(data)
                context["parts"]["rows"][0].update(wrong)
                first(data, context)
        context = parts(data)
        data["definitions"]["open_front"] = "Different question"
        with self.assertRaises(ValueError):
            first(data, context)

    def test_misaligned_notes_rejected(self):
        data = packet(bag="1", boot_form="0")
        for wrong in (dict(gallery="other"), dict(number=2), dict(sha256="b"*64),
                      dict(tests={"bag": "0"})):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                inputs = notes(data, "accessories", cue="Pouch")
                inputs["notes"]["a"*64]["accessories"].update(wrong)
                first(data, inputs)

    def test_inconsistent_counts_and_sides_rejected(self):
        data = packet(bag="1", multiple_containers="1", ear_ornament="1")
        for kwargs in [dict(carry=dict(forms=1, support="hand", side="left")),
                       dict(ears=dict(L="0", R="x", detail="Hidden at right"))]:
            with self.assertRaises(ValueError):
                first(data, notes(data, "accessories", **kwargs))
        source(data)["tests"]["bag"] = "0"
        with self.assertRaises(ValueError):
            first(data)

    def test_invalid_evidence_raises_value_error(self):
        data = packet(bag="u", other="u")
        for invalid, context in [(data, None), (data, dict(notes=[])), (None, {}), ({}, {}),
                                 (dict(data, galleries=[]), {}), (data, dict(parts={}))]:
            with self.assertRaises(ValueError):
                analyze(invalid, context)
        del data["definitions"]
        with self.assertRaises(ValueError):
            analyze(data, {})

    def test_nonfinite_or_unbound_accessory_data_rejected(self):
        data = packet(bag="x", boot_form="u")
        for bad in (dict(carry=dict(forms=float("nan"), support=None, side=None)),
                    dict(footwear=dict(upper_ankle=float("inf"))),
                    dict(footwear=dict(toe=dict(R="Hidden", source="unrelated")))):
            with self.assertRaises(ValueError):
                first(data, notes(data, "accessories", **bad))
