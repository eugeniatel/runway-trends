"""Exercise the legacy command parser and SQLite store with disposable manifests."""

from contextlib import closing, redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

import runway
from runway_core import db as database, evidence


def guard_file(forbidden):
    read = Path.read_bytes

    def checked(path):
        if path == forbidden:
            raise AssertionError("Read a restricted photograph")
        return read(path)
    return checked


def collection(show="test-1"):
    base = f"https://example.invalid/{show}"
    looks = [
        dict(number=n, url=f"{base}/{n}", image=f"{base}/{n}.jpg",
             metadata_tags=["coat", "coat"] if n == 1 else ["bag"])
        for n in (1, 2)
    ]
    looks[0]["visual_draft"] = dict(author="fixture", note="Initial draft", items=[
        dict(family="garment", category="coat", subtype="wrap", evidence="outer layer",
             attributes=dict(
                 color=["blue", "black"],
                 details=[dict(kind="tie", attachment="attached", placement="waist"),
                          dict(kind="tab", attachment="attached", placement="shoulder")],
                 motifs=[dict(kind="dot", scale="small", color=["green", "red"])],
                 reported_fabric=dict(value="jacquard", component="body", source=base))),
        dict(family="garment", category="skirt", subtype="", evidence="hem", attributes={}),
    ])
    return dict(id=show, house="Synthetic", line="Test", season="One", shown="2026-01-01",
                source=base, credit="Fixture", expected=2, looks=looks,
                claims=[dict(speaker="House", scope="collection", summary="Claim", url=base)])


class InventoryCommands(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "inventory.sqlite"
        self.manifest = self.root / "input.json"
        self.show = collection()
        self.import_manifest(self.show)

    def cli(self, *arguments, show="test-1", error=None):
        argv = ["runway.py", "--db", str(self.db), "--show", show, *map(str, arguments)]
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", argv), redirect_stdout(out), redirect_stderr(err):
            if error is not None:
                with self.assertRaises(SystemExit) as raised:
                    runway.main()
                self.assertNotEqual(raised.exception.code, 0)
                self.assertIn(error, err.getvalue())
                return
            runway.main()
        return json.loads(out.getvalue())

    def import_manifest(self, show, **kwargs):
        self.manifest.write_text(json.dumps(show), encoding="utf-8")
        return self.cli("init", self.manifest, **kwargs)

    def checkout(self, name="review", number=1):
        path = self.root / f"{name}.json"
        self.cli("checkout", number, "--out", path)
        return path, json.loads(path.read_text(encoding="utf-8"))

    def history(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT number,stage,note FROM inventories ORDER BY id").fetchall()

    def permission(self, action, decision="allowed", expires_on=None):
        with closing(database.connect(self.db)) as db:
            revision = evidence.permissions(db, "test-1", "gallery")[action]["revision"]
            evidence.set_permission(db, "test-1", "gallery", action, decision, reviewer="fixture",
                                    basis="synthetic", expected_revision=revision, expires_on=expires_on)

    def register(self, *, local=None, remote=True):
        self.cli("migrate")
        event = dict(event_id="test-1")
        with closing(database.connect(self.db)) as db:
            evidence.intake(db, dict(event=event, sources=[dict(
                source_id="gallery", medium="photo", locator=self.show["source"])]))
            if local:
                self.permission("storage")
            slots = []
            for look in self.show["looks"]:
                number = str(look["number"])
                slot = dict(slot_id=number, source_id="gallery", kind="photo", position=number,
                            locator=look["url"], asset_url=look["image"],
                            views=[dict(view_id=number, subject_id="primary")])
                if local and number == "1":
                    slot.update(local_path=str(local), sha256=hashlib.sha256(b"synthetic bytes").hexdigest())
                slots.append(slot)
            evidence.intake(db, dict(event=event, slots=slots))
        if remote:
            self.permission("retrieval")
        self.permission("automated_analysis")

    def suggest(self, number, *, interleave=None, error=None, image=None):
        def respond(request, timeout):
            if isinstance(request, str):
                self.assertIsNone(image)
                self.assertEqual(request, self.show["looks"][number-1]["image"])
                return io.BytesIO(b"synthetic bytes")
            self.assertEqual(request.full_url, "http://localhost:11434/api/chat")
            self.assertEqual(json.loads(request.data)["model"], "fixture-model")
            if interleave:
                interleave()
            content = json.dumps(dict(items=[], note="Obscured in fixture"))
            return io.BytesIO(json.dumps(dict(message=dict(content=content))).encode())

        extra = ["--image", image] if image else []
        with patch.object(runway, "_suggest_open", side_effect=respond):
            return self.cli("suggest", number, "--model", "fixture-model", *extra, error=error)

    def test_suggest_requires_registered_identity_and_permissions_before_access(self):
        with patch.object(runway, "_suggest_open") as network:
            self.cli("suggest", 1, error="migrate")
            self.cli("migrate")
            self.cli("suggest", 1, error="exact source")
            self.register(remote=False)
            self.cli("suggest", 1, error="retrieval")
            for action in ("automated_analysis", "retrieval"):
                for decision, expiry in (("denied", None), ("unknown", None), ("allowed", "2000-01-01")):
                    with self.subTest(action=action, decision=decision):
                        self.permission(action, decision, expiry)
                        self.cli("suggest", 1, error=action)
                self.permission(action)
            with closing(database.connect(self.db)) as db, db:
                db.execute("UPDATE looks SET image='https://example.invalid/wrong' WHERE number=1")
            self.cli("suggest", 1, error="exact source")
            network.assert_not_called()
        self.assertEqual(len(self.history()), 1)

    def test_local_image_requires_exact_permission_and_hash_without_retrieval(self):
        path = self.root / "fixture.jpg"
        path.write_bytes(b"synthetic bytes")
        self.register(local=path, remote=False)
        self.assertEqual(self.suggest(1, image=path)["stage"], "draft")
        with patch.object(runway, "_suggest_open") as network:
            self.cli("suggest", 2, "--image", path, error="registered photograph")
            path.write_bytes(b"different")
            self.cli("suggest", 1, "--image", path, error="SHA-256")
            for action in ("storage", "automated_analysis"):
                for decision, expiry in (("denied", None), ("unknown", None), ("allowed", "2000-01-01")):
                    self.permission(action, decision, expiry)
                    with patch.object(Path, "read_bytes", autospec=True, side_effect=guard_file(path)):
                        self.cli("suggest", 1, "--image", path, error=action)
                self.permission(action)
            network.assert_not_called()
        self.assertEqual(len(self.history()), 2)

    def test_suggest_rechecks_before_local_dispatch_and_before_save(self):
        self.register()

        def revoke(*args, **kwargs):
            self.permission("automated_analysis", "denied")
            return io.BytesIO(b"synthetic bytes")

        with patch.object(runway, "_suggest_open", side_effect=revoke) as network:
            self.cli("suggest", 1, error="automated_analysis")
            self.assertEqual(network.call_count, 1)
        self.permission("automated_analysis")
        self.suggest(1, interleave=revoke, error="automated_analysis")
        self.assertEqual(len(self.history()), 1)
        with self.assertRaises(PermissionError):
            runway._NoRedirect().redirect_request(None)

    def test_remote_digest_or_reference_change_blocks_dispatch(self):
        path = self.root / "registered.ppm"
        self.register(local=path)
        with patch.object(runway, "_suggest_open", return_value=io.BytesIO(b"other image")) as network:
            self.cli("suggest", 1, error="SHA-256")
            self.assertEqual(network.call_count, 1)

        def changed(*args, **kwargs):
            with closing(database.connect(self.db)) as db, db:
                db.execute("UPDATE looks SET url='https://example.invalid/moved' WHERE number=1")
            return io.BytesIO(b"synthetic bytes")

        with patch.object(runway, "_suggest_open", side_effect=changed) as network:
            self.cli("suggest", 1, error="Legacy source changed")
            self.assertEqual(network.call_count, 1)
        self.assertEqual(len(self.history()), 1)

    def test_import_queue_hints_claims_and_reports(self):
        self.assertEqual(self.import_manifest(self.show), dict(show="test-1", looks=2))
        self.assertEqual(self.history(), [(1, "draft", "Initial draft")])
        self.assertEqual([r["number"] for r in self.cli("queue")], [1, 2])
        self.assertEqual(self.cli("claims"), [dict(self.show["claims"][0], show_id="test-1")])
        self.assertEqual(self.cli("hints"), [dict(category=c, metadata_mentions=1) for c in ("bag", "coat")])
        self.assertEqual(self.cli("report", "frequency")[0]["inventoried_looks"], 0)
        pairs = self.cli("report", "pairs", "--stage", "draft")[0]
        self.assertEqual(pairs["results"][0]["key"], ["coat", "skirt"])
        result = self.cli("report", "attributes", "--stage", "draft")[0]
        self.assertEqual([r["key"] for r in result["results"]],
                         [["coat", "black"], ["coat", "blue"], ["skirt", "(unrecorded)"]])
        other = collection("test-2")
        del other["looks"][0]["visual_draft"]
        self.import_manifest(other)
        reports = self.cli("report", "frequency", "--stage", "draft", "--compare", "test-2")
        self.assertEqual([(r["show"], r["inventoried_looks"]) for r in reports],
                         [("test-1", 1), ("test-2", 0)])

    def test_search_preserves_detail_scope_and_sourced_attributes(self):
        query = ("search", "--detail", "tie", "--attachment", "attached", "--motif", "dot",
                 "--pattern-color", "Red", "--attribute", "reported_fabric", "Jacquard")
        self.assertEqual(self.cli(*query)["matching_items"], 0)
        self.assertEqual(self.cli(*query, "--stage", "draft", "--placement", "waist")["look_numbers"], [1])
        self.assertEqual(self.cli(*query, "--stage", "draft", "--placement", "shoulder")["matching_items"], 0)
        path, _ = self.checkout()
        self.cli("review", path, "--by", "reviewer")
        self.assertEqual(self.cli(*query)["matching_items"], 1)

    def test_compare_shares_one_read_snapshot(self):
        self.import_manifest(collection("test-2"))
        report = runway.report
        with closing(database.connect(self.db)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")

            def interleaved(db, args, show):
                first = report(db, args, show)
                if show == "test-1":
                    with writer:
                        writer.executemany("""INSERT INTO inventories(show_id,number,stage,author,note)
                            VALUES (?,2,'draft','fixture','new row')""", [("test-1",), ("test-2",)])
                return first

            args = ("report", "frequency", "--stage", "draft", "--compare", "test-2")
            with patch.object(runway, "report", side_effect=interleaved):
                self.assertEqual([r["inventoried_looks"] for r in self.cli(*args)], [1, 1])
            self.assertEqual([r["inventoried_looks"] for r in self.cli(*args)], [2, 2])

    def test_checkout_review_preserves_revisions_and_rejects_stale_files(self):
        path, doc = self.checkout()
        self.cli("review", path, "--by", "one", show="different", error="selected show")
        self.assertIsNone(doc["based_on"])
        self.assertIsNotNone(doc["based_on_draft"])
        self.assertEqual(doc["note"], "Initial draft")
        self.cli("checkout", 1, "--out", path, error="File exists")
        doc["note"] = "First review"
        path.write_text(json.dumps(doc), encoding="utf-8")
        self.cli("review", path, "--by", "one")
        self.cli("review", path, "--by", "two", error="fresh checkout")
        second, current = self.checkout("second")
        self.assertEqual(current["note"], "First review")
        competitor, _ = self.checkout("competitor")
        current["note"] = "Correction"
        second.write_text(json.dumps(current), encoding="utf-8")
        self.cli("review", second, "--by", "two")
        self.cli("review", competitor, "--by", "one", error="fresh checkout")
        self.assertEqual(self.history(), [(1, "draft", "Initial draft"), (1, "reviewed", "First review"),
                                          (1, "reviewed", "Correction")])
        self.assertEqual([r["number"] for r in self.cli("queue")], [2])

    def test_legacy_checkout_missing_tokens_and_changed_source_cannot_be_submitted(self):
        path, doc = self.checkout()
        for field in ("source_sha256", "based_on_draft", "based_on", "image", "url"):
            with self.subTest(field=field):
                modified = dict(doc)
                del modified[field]
                path.write_text(json.dumps(modified), encoding="utf-8")
                self.cli("review", path, "--by", "one", error="fresh checkout")
        # A different DB can reuse the same integer IDs with different content.
        self.db = self.root / "other.sqlite"
        self.show["looks"][0]["visual_draft"]["items"][0]["evidence"] = "Different item"
        self.import_manifest(self.show)
        path.write_text(json.dumps(doc), encoding="utf-8")
        self.cli("review", path, "--by", "one", error="fresh checkout")
        self.assertEqual(len(self.history()), 1)

    def test_draft_changed_after_checkout_including_initially_empty_look(self):
        self.register()
        for number in (1, 2):
            with self.subTest(number=number):
                path, _ = self.checkout(f"look-{number}", number)
                self.assertEqual(self.suggest(number)["stage"], "draft")
                self.cli("review", path, "--by", "one", error="fresh checkout")
        self.assertEqual([r[1] for r in self.history()], ["draft"] * 3)

    def test_checkout_reads_consistent_snapshot_while_second_connection_commits(self):
        # WAL lets a writer commit after checkout reads reviews, before it reads drafts.
        latest = runway.latest
        with closing(database.connect(self.db)) as other:
            other.execute("PRAGMA journal_mode=WAL")

            def interleave(db, show, number, stage):
                if stage == "draft":
                    with other:
                        other.execute("""INSERT INTO inventories(show_id,number,stage,author,note)
                                         VALUES (?,?,?,'writer','New draft')""", (show, number, stage))
                return latest(db, show, number, stage)

            with patch.object(runway, "latest", side_effect=interleave):
                file, doc = self.checkout()
        self.assertEqual(doc["note"], "Initial draft")
        self.assertEqual(self.history()[-1], (1, "draft", "New draft"))
        self.cli("review", file, "--by", "one", error="fresh checkout")

    def test_interleaved_model_and_review_writes_recheck_both_heads(self):
        self.register()
        self.suggest(1, interleave=lambda: self.suggest(1), error="Retry suggest")
        file, doc = self.checkout()
        self.assertEqual(doc["note"], "Obscured in fixture")
        self.suggest(1, interleave=lambda: self.cli("review", file, "--by", "one"), error="Retry suggest")
        second, _ = self.checkout("after-review")
        self.suggest(1)
        self.cli("review", second, "--by", "two", error="fresh checkout")
        self.assertEqual([r[1] for r in self.history()], ["draft", "draft", "reviewed", "draft"])

    def test_manifest_supersession_replay_conflict_and_review_protection(self):
        first = self.show["looks"][0]
        initial = first["visual_draft"]
        first["supersedes_draft_sha256"] = hashlib.sha256(json.dumps(initial, sort_keys=True).encode()).hexdigest()
        initial["note"] = "Replacement"
        del initial["items"][1]["subtype"], initial["items"][1]["attributes"]
        self.import_manifest(self.show)
        self.import_manifest(self.show)
        self.assertEqual(self.history(), [(1, "draft", "Initial draft"), (1, "draft", "Replacement")])
        initial["note"] = "Stale"
        first["metadata_tags"] = ["different"]
        self.import_manifest(self.show, error="Draft changed")
        self.assertEqual(self.cli("hints")[1]["category"], "coat")
        file, _ = self.checkout()
        self.cli("review", file, "--by", "one")
        self.import_manifest(self.show)
        self.assertEqual(self.history()[-1], (1, "reviewed", "Replacement"))
        self.assertEqual(len(self.history()), 3)

    def test_invalid_import_rolls_back_all_new_rows_and_metadata(self):
        self.show["looks"][0]["metadata_tags"] = []
        self.show["looks"][1]["url"] += "/changed"
        self.import_manifest(self.show, error="Existing reference differs")
        self.assertEqual(self.cli("hints")[1]["category"], "coat")
        other = collection("test-2")
        other["looks"][1]["visual_draft"] = dict(author="fixture", note="", items=[])
        self.import_manifest(other, error="empty inventory")
        self.cli("report", "frequency", show="test-2", error="Unknown show")
        self.assertEqual(len(self.history()), 1)
        self.db = self.root / "fresh.sqlite"
        self.import_manifest(other, error="empty inventory")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master").fetchall(), [])

    def test_invalid_review_leaves_no_partial_inventory(self):
        path, doc = self.checkout()
        attrs = doc["items"][1]["attributes"]
        attrs["reported_material"] = "guess"
        path.write_text(json.dumps(doc), encoding="utf-8")
        self.cli("review", path, "--by", "one", error="item-specific HTTPS source")
        self.assertEqual(len(self.history()), 1)

    def test_migration_preserves_checkout_and_repeat_init(self):
        file, _ = self.checkout()
        with closing(sqlite3.connect(self.db)) as db:
            receipt = database.migrate(db)
        self.import_manifest(self.show)
        self.cli("review", file, "--by", "one")
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], receipt["version"])
        self.assertEqual([r[1] for r in self.history()], ["draft", "reviewed"])
