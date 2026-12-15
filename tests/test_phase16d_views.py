"""Synthetic view evidence only. No files or media are read."""

from copy import deepcopy
import json
import unittest

from runway_core.photo.views import analyze


def packet():
    def still(letter, tests, conflicts):
        return dict(number=1, sha256=letter * 64, source="still-" + letter, lower="open",
                    tests=tests, conflicts=conflicts, regions={})
    definitions = dict(tab="Visible collar tab", piping="Piping on either cuff",
                       fan="Fan-like fold", stripe="Repeated stripe")
    a = still("a", dict(tab="?", piping="u", fan="1", stripe="x"), ["fan"])
    b = still("b", dict(tab="0", piping="x", fan="?", stripe="1"), [])
    return dict(version=1, features=list(definitions), definitions=definitions,
                galleries=[dict(id="first", rows=[a]), dict(id="second", rows=[b])])


def view(**changes):
    record = dict(gallery="first", number=1, sha256="a" * 64, source="contact",
                  locator="plate A", capture="detail", kind="detail", subject="foreground",
                  state="same", linkage="justified", anchors=["split cuffs", "zigzag yoke"],
                  angle="1", evidence="Reverse detail below the collar",
                  answers={"tab": dict(code="1", cue="Bound tab enters the slot")})
    record.update(changes)
    return record


def extra(*records):
    return dict(views_input=dict(version=1, records=list(records)))


def archived():
    """Create a small independent instance of both archive shapes."""
    data, notes = packet(), {}
    sources = dict(s=dict(url="urn:studio", scope="Selected stills and edited clips"))
    meta = dict(version="phase13-evidence-1", as_of="synthetic", definitions={}, codes={},
                row_guide={}, sources=sources, next_view_dictionary={}, other_views_and_limits=[],
                source_limits=["No independent captures established."], inspection_limits="Partial",
                galleries={g["id"]: dict(source=dict(source_id="studio")) for g in data["galleries"]})
    for g in data["galleries"]:
        r = g["rows"][0]
        ids = dict(gallery=g["id"], number=1, sha256=r["sha256"], slot_id="slot",
                   view_id="front", capture_id=r["source"], asset_url="urn:front",
                   gallery_reference="urn:sheet")
        first = g["id"] == "first"
        common = dict(source="s", evidence="Selected frame with yoke and split cuffs")
        preview = dict(common, type="still preview", link="?" if first else "1",
                       position_or_seconds=3, angle="x" if first else "0", motion="x")
        views = [preview]
        if first:
            views.append(dict(common, type="motion samples", link="1", angle="1", motion="1",
                              seconds_span=[2, 6], frames_sampled=3))
        checks = dict(identity_link="1", additional_angle="1" if first else "0",
                      motion="1" if first else "x", line_evidence="u")
        evidence = dict(ids, cue="Asymmetric yoke", subject_id="foreground", source_id="studio",
                        tests=checks, views=views)
        joint = {"tab": "1", "fastening": "?"} if first else {}
        if first:
            evidence["supplement"] = dict(joint, limit="Tab edge clear, join cropped")
        combined = dict(ids, tests={**r["tests"], **checks}, supplement=joint,
                        conflicts={k: "different" for k in r["conflicts"]},
                        previous={"fan": "?"} if first else {}, second12={}, blind13={})
        notes[r["sha256"]] = dict(evidence=evidence, integrated=combined)
    return data, dict(notes=notes, metadata=dict(evidence=meta, integrated=dict(
        version="phase13-private-draft-v1")))


class ViewReconciliation(unittest.TestCase):
    def test_still_only_preserves_every_position_and_state(self):
        data = packet()
        result = analyze(data, {})
        self.assertEqual(result, analyze(data, dict(views_input=None, metadata={}, notes={})))
        self.assertEqual([(r["gallery"], r["number"], r["sha256"]) for r in result["rows"]],
                         [("first", 1, "a" * 64), ("second", 1, "b" * 64)])
        first, second = result["rows"]
        self.assertEqual(first["original"], data["galleries"][0]["rows"][0])
        self.assertEqual(first["disputes_open"], dict(tab="?", piping="u", fan="?", stripe="x"))
        self.assertEqual(first["records"], [])
        self.assertEqual(second["alternatives"], {})
        self.assertEqual(result["summary"]["linked_positions"], 0)
        self.assertIsNone(result["phase13"])

    def test_foreground_and_conditional_answers(self):
        result = analyze(packet(), extra(view(), view(locator="B", capture="B", linkage="provisional",
                                                       angle="0", answers={})))
        first = result["rows"][0]
        self.assertEqual(first["subject"], "foreground")
        self.assertEqual(first["support"], dict(provisional=[2], justified=[1],
                                                additional_angle=[1], motion=[]))
        self.assertEqual(first["alternatives"], {"tab": "1"})
        self.assertEqual(first["disputes_open"]["tab"], "?")
        self.assertFalse(first["readings"]["tab"]["disputed"])
        self.assertEqual(result["summary"]["linked_positions"], 1)
        self.assertEqual(result["rows"][1]["records"], [])

    def test_same_vocabulary_no_answers_from_description(self):
        result = analyze(packet(), extra(view(evidence="Clearly a stripe", answers={})))
        self.assertEqual(result["summary"]["linked_without_codes"], 1)
        self.assertEqual(result["rows"][0]["alternatives"], {})

    def test_no_transfer_across_subject_state_or_uncertain_link(self):
        for changes in (dict(subject="other"), dict(subject="ambiguous"),
                        dict(state="unknown"), dict(state="different"),
                        dict(kind="reference"), dict(linkage="ambiguous", anchors=[]),
                        dict(linkage="unmatched", anchors=[])):
            with self.subTest(changes=changes):
                record = view(**changes)
                row = analyze(packet(), extra(record))["rows"][0]
                self.assertEqual(row["records"][0]["raw"], record)
                self.assertTrue(row["readings"]["tab"]["answers"][0]["withheld"])
                self.assertEqual(row["alternatives"], {})

    def test_insufficient_or_unexamined_answer_is_not_a_negative(self):
        answers = dict(tab=dict(code="x", cue="Cropped"), fan=dict(code="u", cue="Skipped"),
                       piping=dict(code="0", cue="One cuff hidden"),
                       stripe=dict(code="0", cue="Both panels exposed and plain", complete=True))
        row = analyze(packet(), extra(view(answers=answers)))["rows"][0]
        self.assertEqual(row["alternatives"], {"stripe": "0"})
        self.assertEqual(row["original"]["tests"]["piping"], "u")
        self.assertEqual(row["readings"]["piping"]["answers"][0]["withheld"],
                         ["incomplete_negative"])

    def test_repeated_sources_never_outvote_opposition(self):
        opposed = view(locator="C", capture="back",
                       answers={"tab": dict(code="0", complete=True, cue="Clear continuous collar")})
        result = analyze(packet(), extra(view(), view(source="copy"), opposed))
        self.assertEqual(result["summary"]["records"], 3)
        self.assertEqual(result["summary"]["groups"], 2)
        self.assertEqual(len(result["shared_groups"][0]["references"]), 2)
        row = result["rows"][0]
        self.assertTrue(row["readings"]["tab"]["opposed"])
        self.assertEqual(row["alternatives"], {"tab": "?"})

    def test_disagreeing_still_and_different_scope(self):
        reading = view(gallery="second", sha256="b" * 64)
        row = analyze(packet(), extra(reading))["rows"][1]
        self.assertEqual(row["original"]["tests"]["tab"], "0")
        self.assertEqual(row["alternatives"]["tab"], "?")
        self.assertEqual(row["disputes_open"]["tab"], "?")
        reading["state"] = "different"
        row = analyze(packet(), extra(reading))["rows"][1]
        self.assertEqual(row["disputes_open"]["tab"], "0")
        self.assertFalse(row["readings"]["tab"]["opposed"])

    def test_repeated_original_and_ambiguous_targets(self):
        for record in (view(capture="still-a"), view(asset_sha256="b" * 64)):
            with self.subTest(record=record):
                result = analyze(packet(), extra(record))
                self.assertEqual(result["summary"]["linked_positions"], 0)
                self.assertEqual(result["rows"][0]["alternatives"], {})
        result = analyze(packet(), extra(view(), view(gallery="second", sha256="b" * 64)))
        for row in result["rows"]:
            self.assertIn("competing_foreground_targets", row["records"][0]["withheld"])
            self.assertEqual(row["alternatives"], {})

    def test_distinct_motion_samples_only(self):
        record = view(kind="motion", seconds=[0.0, 1.0, 1.25], continuity="edited")
        record["answers"]["tab"]["second"] = 1.0
        result = analyze(packet(), extra(record, view(kind="preview", locator="D", capture="D")))
        self.assertEqual(result["summary"]["motion_records"], 1)
        self.assertEqual(result["summary"]["reported_samples"], 3)
        self.assertEqual(result["rows"][0]["support"]["motion"], [1])
        self.assertEqual(result["rows"][0]["records"][0]["raw"]["continuity"], "edited")
        self.assertEqual(result["rows"][0]["alternatives"], {"tab": "1"})
        for times in ([1], [1, 1], [2, 1], [0, 2], [1, float("inf")], [False, 1]):
            with self.subTest(times=times), self.assertRaises(ValueError):
                analyze(packet(), extra(dict(record, seconds=times)))
        with self.assertRaises(ValueError):
            analyze(packet(), extra(dict(record, kind="preview")))

    def test_repeated_motion_record_is_not_a_second_position(self):
        rec = view(kind="motion", seconds=[1, 2], continuity="unknown", answers={})
        result = analyze(packet(), extra(rec, dict(rec, source="syndication")))
        self.assertEqual(result["summary"]["reported_samples"], 4)
        self.assertEqual(result["summary"]["shared_groups"], 1)
        self.assertEqual(result["summary"]["supported_positions"]["motion"], 1)
        self.assertEqual(result["summary"]["linked_without_codes"], 1)
        self.assertEqual(result["summary"]["differences_from_still"], 0)

    def test_malformed_or_missing_evidence(self):
        for changes in (dict(sha256="c" * 64), dict(gallery="other"), dict(number=True),
                        dict(answers={"new": {"code": "1", "cue": "a"}}),
                        dict(answers={"tab": {"code": 1, "cue": "a"}}),
                        dict(answers={"tab": {"code": "0", "cue": "", "complete": True}}),
                        dict(answers={"tab": {"code": "0", "cue": "a", "complete": 1}}),
                        dict(kind="motion"), dict(angle=1), dict(anchors=["A", "a"]),
                        dict(linkage="confirmed"), dict(evidence="")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                analyze(packet(), extra(view(**changes)))
        for context in (None, dict(notes=None), dict(views_input={}),
                        extra(view(), view(capture="another"))):
            with self.subTest(context=context), self.assertRaises(ValueError):
                analyze(packet(), context)
        with self.assertRaises(ValueError):
            analyze({}, {})

    def test_pure_deterministic_json(self):
        data, context = archived()
        context.update(extra(view()))
        original = deepcopy((data, context))
        result = analyze(data, context)
        self.assertEqual(result, analyze(*original))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        result["rows"][0]["records"][-1]["raw"]["answers"].clear()
        result["rows"][0]["original"]["tests"].clear()
        result["phase13"]["sources"].clear()
        self.assertEqual((data, context), original)


class ArchivedViews(unittest.TestCase):
    def test_reproductions_and_reference_listings_are_not_new_angles(self):
        data, context = archived()
        note = context["notes"]["b" * 64]
        e, i = note["evidence"], note["integrated"]
        ref = dict(source="s", type="carousel reference", position_or_seconds=1,
                   link="0", angle="0", motion="0", evidence="Reference alone")
        e["views"] = [ref, dict(ref, position_or_seconds=2, evidence="Same exposure",
                                sha256="c" * 64, pixels=[40, 80])]
        for record in (e, i):
            record["tests"].update(identity_link="0", motion="0")
        context.update(extra(view(gallery="second", sha256="b" * 64, asset_sha256="c" * 64)))
        row = analyze(data, context)["rows"][1]
        self.assertEqual(row["records"][0]["linkage"], "reference_only")
        self.assertEqual(row["records"][1]["linkage"], "inspected_reference")
        self.assertIn("original_capture", row["records"][2]["withheld"])
        self.assertFalse(any(row["support"].values()))
        self.assertEqual(row["alternatives"], {})

    def test_joint_supplement_not_per_frame(self):
        data, context = archived()
        result = analyze(data, context)
        a, b = result["rows"]
        self.assertEqual(a["alternatives"], {"tab": "1"})
        self.assertEqual(a["supplement"]["fastening"], "?")
        self.assertEqual(a["support"], dict(provisional=[2], justified=[],
                                             additional_angle=[2], motion=[2]))
        self.assertEqual(a["readings"]["tab"]["answers"],
                         [dict(origin="phase13_joint", code="1", withheld=[])])
        self.assertEqual(b["alternatives"], {})
        self.assertEqual(result["summary"]["reported_samples"], 3)
        self.assertEqual(result["summary"]["linked_without_codes"], 1)
        self.assertEqual(result["summary"]["records"], 3)
        self.assertEqual(len(result["shared_groups"]), 1)
        self.assertEqual(a["records"][0]["group"], b["records"][0]["group"])
        self.assertEqual(a["records"][0]["linkage"], "ambiguous")
        self.assertEqual(b["records"][0]["linkage"], "provisional")

    def test_other_angle_still_indices_not_motion(self):
        data, context = archived()
        note = context["notes"]["a" * 64]
        e, i = note["evidence"], note["integrated"]
        e["views"][-1] = dict(type="house detail", source="s", position_or_seconds=[1, 4],
                              link="1", angle="1", motion="0", evidence="Reverse collar")
        e["tests"]["motion"] = i["tests"]["motion"] = "x"
        result = analyze(data, context)
        self.assertEqual(result["summary"]["reported_samples"], 0)
        self.assertEqual(result["rows"][0]["support"]["additional_angle"], [2])

    def test_ordered_clip_and_revisit(self):
        data, context = archived()
        note = context["notes"]["a" * 64]
        e, i = note["evidence"], note["integrated"]
        e["views"][-1] = dict(type="motion samples", source="s", position_or_seconds=[1, 4],
                              link="1", angle="1", motion="1", evidence="Changing sleeve outline")
        del e["supplement"]
        e.update(waist_revisit=dict(target="outer", geometric="fold", release="obscured",
                                    next="oblique"), waist_shape="?", waist_belt="x")
        i["supplement"] = dict(waist_shape="?", waist_belt="x")
        result = analyze(data, context)
        self.assertEqual(result["summary"]["reported_samples"], 2)
        self.assertEqual(result["rows"][0]["supplement"], i["supplement"])
        self.assertEqual(result["rows"][0]["alternatives"], {})

    def test_mismatched_archive_rejected(self):
        for mutate in (lambda e, i: e.update(subject_id="background"),
                       lambda e, i: i.update(number=True),
                       lambda e, i: i.update(sha256="f" * 64),
                       lambda e, i: e.update(capture_id="other"),
                       lambda e, i: i.update(supplement={}),
                       lambda e, i: i.update(previous={}),
                       lambda e, i: e["views"][0].update(motion="1"),
                       lambda e, i: e["views"][1].update(frames_sampled=1),
                       lambda e, i: e["views"][1].update(source="absent"),
                       lambda e, i: e.update(views=[])):
            data, context = archived()
            note = context["notes"]["a" * 64]
            mutate(note["evidence"], note["integrated"])
            with self.subTest(mutate=mutate), self.assertRaises(ValueError):
                analyze(data, context)
