"""Publisher metadata only, with synthetic identities and supplied hashes."""

from copy import deepcopy
import sqlite3
import unittest

from runway_core import evidence
from runway_core.db import migrate
from runway_core.evidence.enrichment import enrich_legacy_packet
from tests.test_phase2_vogue import SHOW, row


class Enrichment(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        migrate(self.db)
        self.packet = evidence.legacy_packet(dict(SHOW, looks=[row(1), row(2)]))
        slot = self.packet["slots"][0]
        self.update = dict(slot_id=slot["slot_id"], view_id=slot["views"][0]["view_id"],
                           asset_url=slot["asset_url"], sha256="ab" * 32, width=2, height=3,
                           angle="front", usable=True, anchors=["Synthetic cuff"])

    def test_copy_preview_intake_and_no_inferred_match(self):
        before = deepcopy(self.packet)
        result = enrich_legacy_packet(self.db, self.packet, [self.update])
        self.update["anchors"].append("another")
        self.assertEqual(self.packet, before)
        self.assertEqual(result["slots"][1], before["slots"][1])
        self.assertFalse(self.db.execute("SELECT 1 FROM evidence_events").fetchone())
        evidence.intake(self.db, result)
        records = evidence.records(self.db, "fixture")
        self.assertEqual([r["sha256"] for r in records], ["ab" * 32, None])
        self.assertEqual([r["usable"] for r in records], [1, None])
        self.assertEqual(records[0]["status"], "unmatched")
        self.assertEqual(result["slots"][0]["views"][0]["anchors"], ["Synthetic cuff"])
        with self.assertRaisesRegex(ValueError, "immutable"):
            enrich_legacy_packet(self.db, self.packet, [self.update])
        self.assertEqual(records, evidence.records(self.db, "fixture"))

    def test_preserve_identity_reject_overwrite_and_unsupported_fields(self):
        for patch in [dict(slot_id="missing"), dict(asset_url="https://example.invalid/other"),
                      dict(view_id="other"), dict(match_revision=1), dict(position=2),
                      dict(sha256="bad"), dict(usable=1), dict(usable=None)]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                enrich_legacy_packet(self.db, self.packet, [dict(self.update, **patch)])
        with self.assertRaises(ValueError):
            enrich_legacy_packet(self.db, self.packet, [self.update, self.update])
        self.packet["slots"][0]["views"][0].update(usable=False)
        with self.assertRaises(ValueError):
            enrich_legacy_packet(self.db, self.packet, [self.update])
        self.assertFalse(self.db.execute("SELECT 1 FROM evidence_events").fetchone())

    def test_storage_checked_during_preview_and_again_at_intake(self):
        event = "fixture"
        source = self.packet["sources"][0]["source_id"]
        evidence.intake(self.db, dict(event=self.packet["event"], sources=self.packet["sources"]))
        update = dict(self.update, local_path="/synthetic/unused")
        with self.assertRaises(PermissionError):
            enrich_legacy_packet(self.db, self.packet, [update])
        args = dict(reviewer="fixture", basis="Synthetic decision")
        evidence.set_permission(self.db, event, source, "storage", "allowed", expected_revision=0, **args)
        result = enrich_legacy_packet(self.db, self.packet, [update])
        evidence.set_permission(self.db, event, source, "storage", "denied", expected_revision=1, **args)
        with self.assertRaises(PermissionError):
            evidence.intake(self.db, result)
        self.assertFalse(evidence.records(self.db, event))
