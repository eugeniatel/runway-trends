"""Only synthetic work databases and supplied metadata, no external inputs."""
import copy
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

from runway_core import evidence as ev
from runway_core.db import migrate


def slot(name, *, subject="foreground", source="gallery", kind="photo",
         angle="front", usable=True, **kwargs):
    return dict(slot_id=name, locator="https://example.invalid/" + name,
                source_id=source, kind=kind, **kwargs,
                views=[dict(view_id=name, subject_id=subject, angle=angle, usable=usable)])


def film(name, start=0, kind="frame", group=None, **kwargs):
    return slot(name, source="film", kind=kind, start_ms=start,
                capture_id=group or name, **kwargs)


VIDEO = dict(source_id="film", locator="https://example.invalid/video", medium="video")
WHY = dict(reviewer="fixture", basis="Compare braid and notch")


class Registry(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        migrate(self.db)
        self.initial = ev.synthetic_case("E")
        ev.intake(self.db, self.initial)

    def add(self, *slots, **extras):
        return ev.intake(self.db, dict(event={"event_id": "E"}, slots=list(slots), **extras))

    def review(self, view="front", appearance="a", status="matched", previous=0, **kw):
        return ev.review(self.db, "E", view, status, appearance, expected_revision=previous, **WHY, **kw)

    def links(self):
        return {r[0]: (r[1], r[2]) for r in self.db.execute(
            "SELECT view_id,appearance_id,match_revision FROM evidence_current_matches WHERE event_id='E'")}

    def report(self, **filters):
        return ev.coverage(self.db, "E", **filters)

    def test_partial_numberless_import_and_unknowns(self):
        self.assertEqual(ev.intake(self.db, self.initial), "E")
        self.add(slot("untitled"), sources=[dict(VIDEO, availability="unavailable")])
        report = self.report()
        self.assertEqual(report["collection"]["dispositions"], {"unmatched": 2})
        self.assertEqual(report["collection"]["matched_appearances"], 0)
        self.assertIsNone(report["collection"]["fraction"])
        self.assertIsNone(report["sequence"]["gaps"])
        self.assertIsNone(report["by_source"]["gallery"]["unrepresented_numbers"])
        self.assertIsNone(report["anatomical"])
        self.assertIsNone(report["detail"])
        self.assertIsNone(report["independence"]["independent_sequences"])
        self.assertEqual(report["views"]["video_sources"], {"unavailable": 1})
        self.assertEqual(self.links(), {})
        self.assertEqual(self.db.execute("SELECT count(*) FROM shows").fetchone()[0], 0)

    def test_preview_and_extended_registry_never_promote_proposals(self):
        packet = ev.synthetic_case("fresh", extended=True)
        packet["slots"].append(dict(slot("possible"), asset_url="https://example.invalid/other/file.jpg"))
        packet["slots"].append(dict(slot("another"), asset_url="https://example.invalid/media/file.jpg"))
        packet["slots"].append(dict(slot("small"), asset_url="https://example.invalid/media/file-w640.jpg"))
        self.db.execute("BEGIN")
        self.review()
        preview = ev.preview(self.db, packet)
        self.assertIn("same_filename", [pair["reason"] for pair in preview["duplicates"]])
        self.assertIn("possible_derivative", [pair["reason"] for pair in preview["duplicates"]])
        self.assertTrue(self.db.in_transaction)
        self.assertEqual(self.links(), {"front": ("a", 1)})
        self.assertEqual(self.db.execute("SELECT count(*) FROM evidence_events").fetchone()[0], 1)
        self.db.rollback()
        ev.intake(self.db, packet)
        self.assertEqual(preview, ev.proposals(self.db, "fresh"))
        self.assertEqual(ev.coverage(self.db, "fresh")["collection"]["linked_views"], 0)
        registry = ev.registry(self.db, "fresh")
        self.assertEqual(registry["event"]["year"], 2027)
        self.assertEqual(len(registry["sources"]), 3)
        for source in registry["sources"]:
            self.assertEqual(source["permissions"]["storage"]["decision"], "unknown")
        with self.assertRaises(ev.Quarantined):
            ev.preview(self.db, dict(event=dict(event_id="new", year=2027, season="SS26")))

    def test_sequence_identity_is_not_independence(self):
        self.add(slot("one", capture_id="one"), slot("two", capture_id="two"),
                 captures=[dict(capture_id=k, sequence_id="same", basis="Archive")
                           for k in ("one", "two")])
        self.review("one")
        self.review("two")
        data = self.report()["independence"]
        self.assertEqual(data["documented_sequences"], 1)
        self.assertIsNone(data["independent_sequences"])
        self.add(captures=[dict(capture_id="one", independence_group="first", independence_basis="Archive")])
        with self.assertRaises(ev.Quarantined):
            self.add(captures=[dict(capture_id="two", independence_group="other", independence_basis="Archive")])
        self.add(captures=[dict(capture_id="two", independence_group="first", independence_basis="Archive")])
        self.assertEqual(self.report()["independence"]["independent_sequences"], 1)

    def test_nested_transaction_and_foreign_keys(self):
        self.db.execute("BEGIN")
        self.review()
        with self.assertRaises(ev.Quarantined):
            self.add(slot("leak"), slot("other", source="missing"))
        self.assertEqual(len(ev.records(self.db, "E")), 1)
        self.assertEqual(self.links(), {"front": ("a", 1)})
        self.db.rollback()
        self.assertEqual(self.links(), {})
        self.db.execute("PRAGMA foreign_keys=OFF")
        with self.assertRaises(ValueError):
            self.review()

    def test_isolation_idempotency_collisions_and_legacy_show_guard(self):
        ev.intake(self.db, ev.synthetic_case("F"))
        self.review()
        self.assertEqual(ev.coverage(self.db, "F")["collection"]["linked_views"], 0)
        for bad in (dict(event=dict(event_id="E", house="Other")),
                    dict(event=dict(event_id="E"), sources=[dict(VIDEO, event_id="F")]),
                    dict(event=dict(event_id="E"), sources=[dict(VIDEO, event={"house": "Other"})]),
                    dict(event=dict(event_id="E"), appearances=[dict(appearance_id="a", basis="Other")]),
                    dict(event=dict(event_id="E"), appearances=[dict(appearance_id="c", walk_id="walk-a", basis="Copy")]),
                    dict(event=dict(event_id="E"), sources=[dict(VIDEO, permissions={"analysis": "allowed"})]),
                    dict(event=dict(event_id=" ")), dict(event=dict(event_id=1))):
            with self.subTest(bad=bad), self.assertRaises(ev.Quarantined):
                ev.intake(self.db, bad)
        for key in ("view_id", "subject_id"):
            packet = copy.deepcopy(self.initial)
            packet["slots"][0]["views"][0][key] = "collision"
            with self.assertRaises(ev.Quarantined):
                ev.intake(self.db, packet)
        self.db.execute("INSERT INTO shows VALUES ('legacy','Other','rtw','ss','2001-01-01',1,'s','c')")
        with self.assertRaises(ev.Quarantined):
            ev.intake(self.db, ev.synthetic_case("legacy"))
        self.assertEqual(self.links(), {"front": ("a", 1)})
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_numbering_is_not_a_census(self):
        self.add(slot("one", source="partial", position="01"), slot("three", source="partial", position=3),
                 sources=[dict(source_id="partial", medium="photo", locator="ref", numbering="one_based",
                               stated_count=3)])
        self.assertEqual(self.report()["by_source"]["partial"]["unrepresented_numbers"], 1)
        with self.assertRaises(ev.Quarantined):
            self.add(slot("also-one", source="partial", position=1))
        self.add(slot("two", source="partial", position=2))
        self.review("one")
        data = self.report()
        self.assertEqual(data["by_source"]["partial"]["unrepresented_numbers"], 0)
        self.assertIsNone(data["collection"]["fraction"])
        ev.intake(self.db, dict(event=dict(event_id="E", verified_total=4, total_basis="Independent list")))
        self.assertEqual(self.report()["collection"]["fraction"], 0.25)
        self.assertEqual(self.report()["collection"]["missing"], 3)

    def test_conflicting_census_cannot_be_used_even_for_one_source(self):
        ev.intake(self.db, dict(event=dict(event_id="E", verified_total=1, total_basis="Recheck")))
        self.add(film("other", angle="side"), sources=[VIDEO])
        self.review()
        self.review("other", "b")
        data = self.report(angles=["front"])
        self.assertTrue(data["collection"]["total_conflict"])
        self.assertIsNone(data["by_source"]["gallery"]["collection"]["fraction"])

    def test_proposals_do_not_authorize_matches(self):
        suggestions = ev.proposals(self.db, "E")
        self.assertEqual([len(x["shared_anchors"]) for x in suggestions["matches"]], [2, 1])
        self.assertEqual(self.links(), {})
        self.review(status="candidate")
        self.assertEqual(self.links(), {})
        with self.assertRaises(ValueError):
            self.review(previous=0)
        with self.assertRaises(ValueError):
            ev.review(self.db, "E", "front", "matched", "a", reviewer="fixture", basis=" ", expected_revision=1)
        self.review(previous=1)
        self.assertEqual(self.links(), {"front": ("a", 2)})
        self.review(status="disputed", previous=2)
        self.assertEqual(self.links(), {})
        self.review(status="rejected", previous=3)
        self.assertEqual(self.links(), {})
        self.review(appearance="b", previous=4)
        self.assertEqual(self.links(), {"front": ("b", 5)})
        self.assertEqual([r["status"] for r in ev.history(self.db, "E", "front")],
                         ["candidate", "matched", "disputed", "rejected", "matched"])
        for sql in ["UPDATE evidence_reviews SET basis='oops'", "DELETE FROM evidence_reviews"]:
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)

    def test_assets_derivatives_and_subject_conflicts(self):
        self.add(slot("full", asset_url="https://example.invalid/x.jpg", sha256="a"*64, capture_id="P"),
                 slot("copy", sha256="A"*64), slot("same", asset_url="https://example.invalid/x.jpg"),
                 slot("small", kind="resize", parent_id="full"),
                 slot("crop", kind="crop", parent_id="small"),
                 slot("syndicated", source="other", kind="syndication", parent_id="crop"),
                 sources=[dict(source_id="other", locator="ref", medium="photo")],
                 captures=[dict(capture_id="P", photographer="Studio A", house_relation="supplied",
                                sequence_id="sequence", agency="Agency", basis="original credit")])
        self.assertGreaterEqual(len(ev.proposals(self.db, "E")["duplicates"]), 5)
        for name in ("full", "copy", "same", "small", "crop", "syndicated"):
            self.review(name)
        data = self.report()
        self.assertEqual(data["collection"]["linked_views"], 6)
        self.assertEqual(data["collection"]["matched_appearances"], 1)
        self.assertEqual(data["independence"]["capture_groups"], 1)
        self.assertEqual(data["independence"]["house_relation"], {"supplied": 1})
        self.assertEqual(data["independence"]["documented_sequences"], 1)
        self.assertEqual(data["views"]["usable_groups_by_appearance"]["a"], {"front": 1})
        self.review("crop", "b", previous=1)
        self.assertEqual(self.links(), {})
        self.assertEqual(self.report()["collection"]["dispositions"]["disputed"], 6)
        self.review("crop", "b", status="rejected", previous=2)
        self.assertEqual(len(self.links()), 5)
        for bad in (slot("wrong", kind="crop", parent_id="full", angle="back"),
                    slot("wrong", kind="crop", parent_id="full", subject="behind"),
                    slot("wrong", kind="crop", parent_id="full", capture_id="other"),
                    slot("wrong", sha256="a"*64, capture_id="other"),
                    slot("wrong", asset_url="https://example.invalid/x.jpg", capture_id="other"),
                    slot("small", kind="resize", subject="missing")):
            with self.subTest(bad=bad), self.assertRaises(ev.Quarantined):
                self.add(bad)

    def test_film_multiple_subjects_states_and_timing(self):
        first = film("first", group="approach")
        first["views"].append(dict(view_id="behind", subject_id="rear", usable=True, angle="side"))
        self.add(first, film("next", start=40, group="approach"),
                 film("turn", start=50, end_ms=420, kind="clip", edit="continuous",
                      timebase_verified=True, playback=1.0, phase="turn"),
                 film("cut", start=500, end_ms=800, kind="clip", edit="cut",
                      timebase_verified=True, playback=1),
                 film("slow", start=920, end_ms=990, kind="clip", edit="continuous",
                      timebase_verified=True, playback=0.5),
                 film("unknown", start=990, end_ms=1200, kind="clip"),
                 sources=[VIDEO], states=[dict(appearance_id="a", state_id=name, description=name,
                                              ordinal=i) for i, name in enumerate(["before","after"], 1)])
        self.review("first", state_id="before")
        self.review("next", state_id="after")
        self.review("behind", "b")
        for name in ("turn", "cut", "slow", "unknown"):
            self.review(name)
        records = {r["view_id"]: r for r in ev.records(self.db, "E")}
        self.assertEqual([records[k]["state_id"] for k in ("first", "next")], ["before", "after"])
        self.assertEqual(records["turn"]["timed_ms"], 370)
        self.assertEqual(self.report()["views"]["timed_clips"], 1)
        self.assertEqual(self.report()["collection"]["matched_appearances"], 2)
        self.review("behind", "a", previous=1)
        self.assertFalse(set(self.links()).intersection({"first", "next", "behind"}))
        for bad in (film("bad", start=-1), film("bad", start=True), film("bad", start=1.5),
                    film("bad", start=2, end_ms=2, kind="clip"), film("bad", playback=float("inf")),
                    film("bad", end_ms=1), slot("bad", edit="cut"), slot("bad", kind="frame", start_ms=1)):
            with self.subTest(bad=bad), self.assertRaises(ev.Quarantined):
                self.add(bad)

    def test_finale_replay_and_nested_crop_cannot_supply_their_own_walk(self):
        self.add(film("finale"), film("repeat", start=100, edit="replay"),
                 slot("crop", parent_id="repeat", kind="crop"),
                 slot("second", parent_id="crop", kind="resize"),
                 slot("detail", parent_id="finale", kind="crop"), sources=[VIDEO])
        self.review("finale", role="finale")
        self.review("repeat", role="replay")
        for name in ("crop", "second", "detail"):
            with self.assertRaises(ValueError):
                self.review(name)
        self.review("second", role="replay")
        self.assertEqual(self.links(), {})
        self.review()
        self.assertEqual(len(self.links()), 4)
        self.assertEqual(self.report()["collection"]["matched_appearances"], 1)
        self.review(status="disputed", previous=1)
        self.assertEqual(self.links(), {})

    def test_orders_reversals_cycles_withdrawals_and_stale_support(self):
        self.add(slot("second"), slot("third"), slot("end"),
                 appearances=[dict(appearance_id="c", walk_id="c", basis="third entrant")])
        self.review()
        self.review("second", "b")
        self.review("third", "c")
        self.review("end", "b", role="finale")

        def edge(key, before, after, kind="reconciled", **kwargs):
            ev.record_order(self.db, "E", key, before_view=before, after_view=after, source_id="gallery",
                            locator="ref", kind=kind, **WHY, **kwargs)

        with self.assertRaises(ValueError):
            edge("no", "front", "end")
        edge("p", "second", "front", "published")
        edge("e", "front", "second", "edited")
        edge("r", "front", "second")
        edge("s", "second", "third")
        self.assertEqual(self.report()["sequence"]["reconciled_pairs"], 2)
        edge("t", "third", "front")
        self.assertEqual(self.report()["sequence"]["disputed_pairs"], 3)
        self.assertEqual(self.report()["sequence"]["reconciled_pairs"], 0)
        edge("t", "third", "front", status="rejected", expected_revision=1)
        self.assertEqual(self.report()["sequence"]["reconciled_pairs"], 2)
        self.review(status="disputed", previous=1)
        self.review(previous=2)
        sequence = self.report()["sequence"]
        self.assertEqual(sequence["reconciled_pairs"], 1)
        self.assertFalse(next(o for o in sequence["orders"] if o["order_id"] == "r")["current"])

    def test_six_dimensions_opportunities_and_restricted_comparisons(self):
        def target(key, appearance, unit, eligible="eligible", feature=None):
            return dict(target_id=key, appearance_id=appearance, region="hand", side="left",
                        eligibility=eligible, feature=feature, unit=unit, basis="Declared population",
                        requirement="Inspect entire surface")

        self.add(slot("nails", kind="detail", source="details", width=1200, height=800, angle=None),
                 slot("second"), slot("obscured", usable=False),
                 sources=[dict(source_id="details", locator="ref", medium="photo")],
                 targets=[target("hand", "a", "appearance"), target("hand2", "b", "appearance"),
                          target("thumb", "a", "digit1", feature="finish"),
                          target("index", "a", "digit2", feature="finish"),
                          target("extra", "b", "digit1", "unknown", "finish"),
                          target("excluded", "b", "digit2", "excluded", "finish")])
        self.review()
        self.review("second", "b")
        self.review("obscured")
        self.review("nails")
        clear = dict(visibility="clear", cue="Edges and surface in focus", reviewer="fixture",
                     adequate=True, measurable=True)
        for view in ("second", "obscured"):
            with self.assertRaises(ValueError):
                ev.assess(self.db, "E", "thumb", view, **clear)
        for view in ("nails", "front"):
            ev.assess(self.db, "E", "hand", view, **clear)
        ev.assess(self.db, "E", "thumb", "nails", **clear)
        ev.assess(self.db, "E", "index", "nails", visibility="occluded", cue="Only fingertip in view",
                  limitation="Obscured by sleeve", reviewer="fixture", next_evidence="Turn")
        report = self.report()
        hand, = report["anatomical"]
        self.assertEqual((hand["eligible"], hand["adequate"], hand["examined"]), (2, 1, 1))
        finish, = report["detail"]
        self.assertEqual((finish["eligible"], finish["examined"], finish["adequate"],
                          finish["measurable"], finish["unresolved"]), (2, 2, 1, 1, 1))
        self.assertEqual((finish["eligibility_unknown"], finish["excluded"]), (1, 1))
        self.assertEqual(finish["visibility_limits"], {"occluded": 1})
        self.assertEqual(report["by_source"]["gallery"]["detail"][0]["examined"], 0)
        self.assertEqual(self.report(angles=["front"])["detail"][0]["unresolved"], 2)
        self.assertEqual(self.report(min_width=1200)["detail"][0]["adequate"], 1)
        self.review("nails", status="disputed", previous=1)
        self.review("nails", previous=2)
        self.assertEqual(self.report()["detail"][0]["examined"], 0)
        ev.assess(self.db, "E", "thumb", "nails", expected_revision=1, **clear)
        self.assertEqual(self.report()["detail"][0]["adequate"], 1)

    def test_separate_rights_and_local_references_without_reading_assets(self):
        source = "gallery"
        rights = ev.permissions(self.db, "E", source)
        self.assertEqual(set(rights), {"retrieval", "storage", "derivatives", "automated_analysis",
                                       "training", "evaluation", "publication"})
        self.assertEqual({r["decision"] for r in rights.values()}, {"unknown"})
        local = slot("local", local_path="/nonexistent/synthetic-reference.jpg")
        for action in (*rights, "unsupported"):
            with self.assertRaises(PermissionError):
                ev.require_use(self.db, "E", source, action)
        with self.assertRaises(PermissionError):
            self.add(slot("should-rollback"), local)
        self.assertEqual(len(ev.records(self.db, "E")), 1)
        for bad in ("file:///not/a/file", "/synthetic/x.png", "data:image/png;base64,XXX"):
            for field in ("asset_url", "locator"):
                with self.assertRaises(ev.Quarantined):
                    self.add(dict(slot("test"), **{field: bad}))
        ev.set_permission(self.db, "E", source, "storage", "allowed", expected_revision=0, **WHY)
        self.add(local)
        with self.assertRaises(PermissionError):
            ev.require_use(self.db, "E", source, "evaluation")
        derivative = slot("crop", kind="crop", parent_id="local", local_path="/nonexistent/crop.jpg")
        with self.assertRaises(PermissionError):
            self.add(derivative)
        ev.set_permission(self.db, "E", source, "derivatives", "allowed", expected_revision=0, **WHY)
        self.add(derivative)
        ev.set_permission(self.db, "E", source, "storage", "denied", expected_revision=1, **WHY)
        with self.assertRaises(PermissionError):
            ev.require_use(self.db, "E", source, "storage")
        ev.set_permission(self.db, "E", source, "storage", "allowed", expected_revision=2,
                          expires_on="2000-01-01", **WHY)
        with self.assertRaises(PermissionError):
            ev.require_use(self.db, "E", source, "storage")
        with self.assertRaises(ValueError):
            ev.set_permission(self.db, "E", source, "storage", "allowed", expected_revision=2, **WHY)
        self.assertEqual(ev.permissions(self.db, "E", source)["storage"]["decision"], "expired")

    def test_cli_synthetic_correction_and_unknown_database(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "work.sqlite"

            def run(*args, data=None, fail=False):
                command = [sys.executable, "-B", "-m", "runway_core.evidence", "--db", str(path), *args]
                result = subprocess.run(command, cwd=root, text=True, input=json.dumps(data),
                                        capture_output=True, timeout=10)
                if fail:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertNotIn("Traceback", result.stderr)
                    return
                self.assertEqual(result.returncode, 0, result.stderr)
                return json.loads(result.stdout)

            run("coverage", "E", fail=True)
            self.assertFalse(path.exists())
            db = sqlite3.connect(path)
            try:
                migrate(db)
            finally:
                db.close()
            run("intake", "-", data=run("example", "E"))
            run("check", "E", "gallery", "evaluation", fail=True)
            run("permit", "E", "gallery", "evaluation", "allowed", "--reviewer", "fixture",
                "--basis", "Synthetic license", "--expected-revision", "0")
            self.assertEqual(run("check", "E", "gallery", "evaluation")["revision"], 1)
            for i, (status, look) in enumerate((("matched", "a"), ("disputed", "a"), ("matched", "b"))):
                result = run("review", "E", "front", status, look, "--reviewer", "fixture",
                             "--basis", "Synthetic cuff and notch", "--expected-revision", str(i))
                self.assertEqual(result["revision"], i+1)
                self.assertEqual(run("coverage", "E")["collection"]["matched_appearances"],
                                 int(status == "matched"))
            self.assertEqual(run("records", "E")[0]["appearance_id"], "b")
            self.assertEqual(len(run("history", "E", "front")), 3)
