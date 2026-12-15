"""Synthetic D35/D42 review paths through the shared migrations and evidence API."""

import sqlite3
import unittest

from runway_core import evidence, observations as obs
from runway_core.db import migrate


class ObservationReviewTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        migrate(self.db)
        evidence.intake(self.db, evidence.synthetic_case("E"))
        self.match("matched", 0)
        obs.install_rules(self.db)
        obs.add_entity(self.db, "E", "a", "wearer", "subject", "wearer")
        obs.add_entity(self.db, "E", "a", "shoe", "physical_item", "shoe", subject_id="wearer")

    def match(self, status, previous):
        evidence.review(self.db, "E", "front", status, "a", reviewer="fixture",
                        basis="Compare notched collar and braid", expected_revision=previous)

    def packet(self, reviewer):
        return obs.blind_packet(self.db, "E", "a", reviewer=reviewer)

    def record(self, author, stage="draft", *, entity="shoe", match=1, token=None, **options):
        source = dict(view_id="front", match_revision=match) if token is None else dict(token=token)
        params = dict(rule_revision=obs.rule(self.db, "toe_exposure")["rule_revision"],
                      author=author, method="inspection-v1", stage=stage, region="toe",
                      side="left", reason="Traced the edge around the opening",
                      evidence=[dict(source, visibility="clear", clue="Hosiery through aperture")])
        params.update(options)
        return obs.record(self.db, "E", entity, "toe_exposure", "present", **params)

    def current_ids(self, stage, **options):
        rows = obs.current(self.db, "E", stage=stage, feature_id="toe_exposure", **options)
        return [row["revision_id"] for row in rows]

    def detail(self, revision):
        return obs.detail(self.db, "E", revision)

    def test_blind_packet_contains_only_tokens_and_ignores_proposals_and_reviews(self):
        packet = self.packet("first")
        self.assertTrue(packet)
        for view in packet:
            self.assertEqual(set(view), {"token"})
            self.assertTrue(view["token"])
            self.assertNotEqual(view["token"], "front")
        self.record("proposer")
        second = self.record("second", "blind", token=self.packet("second")[0]["token"])
        self.assertEqual(self.packet("first"), packet)
        first = self.record("first", "blind", token=packet[0]["token"])
        for author, revision in [("first", first), ("second", second)]:
            self.assertEqual(self.current_ids("blind", reviewer=author), [revision])
            self.assertEqual(self.detail(revision)["inputs"], [])
        with self.assertRaises(ValueError):
            self.current_ids("blind")
        self.assertEqual(self.current_ids("adjudication"), [])

    def test_blind_submission_rejects_prior_contributors_hints_and_foreign_tokens(self):
        draft = self.record("proposer")
        with self.assertRaises(ValueError):
            token = self.packet("proposer")[0]["token"]
            self.record("proposer", "blind", token=token)
        own_token = self.packet("first")[0]["token"]
        for author, kwargs in [("first", {}), ("second", {"token": own_token}),
                               ("first", {"token": own_token, "inputs": [draft]})]:
            with self.subTest(author=author, kwargs=kwargs), self.assertRaises(ValueError):
                self.record(author, "blind", **kwargs)
        self.assertEqual(self.current_ids("blind", reviewer="first"), [])

    def test_packet_key_requires_evaluation_rights_and_is_separate_from_packet(self):
        packet = self.packet("reader")
        with self.assertRaises(PermissionError):
            obs.packet_key(self.db, "E", "a", reviewer="reader")
        evidence.set_permission(self.db, "E", "gallery", "evaluation", "allowed",
                                reviewer="test", basis="Synthetic only", expected_revision=0)
        key, = obs.packet_key(self.db, "E", "a", reviewer="reader")
        self.assertEqual(key["token"], packet[0]["token"])
        self.assertEqual(key["view_id"], "front")
        self.assertNotIn("locator", packet[0])
        self.match("disputed", 1)
        self.assertEqual(obs.packet_key(self.db, "E", "a", reviewer="reader"), [])

    def test_known_exposure_and_self_adjudication_rejected(self):
        with self.assertRaises(ValueError):
            self.packet("fixture")  # Phase 2 matcher
        token = self.packet("assessor")[0]["token"]
        evidence.intake(self.db, dict(event=dict(event_id="E"), targets=[
            dict(target_id="opening", appearance_id="a", region="foot", side="left",
                 feature="toe_exposure", unit="shoe", eligibility="eligible",
                 requirement="distinguish opening", basis="fixture")]))
        evidence.assess(self.db, "E", "opening", "front", reviewer="assessor",
                        visibility="clear", cue="Opening", expected_revision=0)
        with self.assertRaises(ValueError):
            self.record("assessor", "blind", token=token)
        draft = self.record("author")
        review = self.record("reader", "assisted", inputs=[draft])
        with self.assertRaises(ValueError):
            self.record("author", "adjudication", inputs=[review])

    def test_discovery_of_unproposed_item_in_both_review_paths(self):
        self.record("proposer")
        token = self.packet("first")[0]["token"]
        obs.add_entity(self.db, "E", "a", "missed", "physical_item", "second shoe",
                       subject_id="wearer")
        blind = self.record("first", "blind", entity="missed", token=token)
        assisted = self.record("second", "assisted", entity="missed", unproposed=True)
        self.assertEqual(self.detail(assisted)["inputs"], [])
        final = self.record("judge", "adjudication", entity="missed", inputs=[blind, assisted])
        self.assertCountEqual(self.detail(final)["inputs"], [blind, assisted])
        self.assertEqual(self.current_ids("adjudication"), [final])
        self.assertEqual(len(self.current_ids("draft")), 1)

    def test_review_pins_are_mandatory_and_scoped_to_the_proposition(self):
        with self.assertRaises(ValueError):
            self.record("reviewer", "assisted")
        draft = self.record("proposer")
        for options in [{}, {"unproposed": True}, {"side": "right", "inputs": [draft]}]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.record("reviewer", "assisted", **options)
        for inputs in [[], [draft]]:
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                self.record("judge", "adjudication", inputs=inputs)
        self.assertEqual(self.current_ids("assisted", reviewer="reviewer"), [])

    def test_draft_change_invalidates_assisted_chain_and_preserves_blind_review(self):
        draft = self.record("proposer")
        assisted = self.record("second", "assisted", inputs=[draft])
        blind = self.record("first", "blind", token=self.packet("first")[0]["token"])
        final = self.record("judge", "adjudication", inputs=[assisted, blind])
        revised = self.record("proposer", previous=draft, reason="Correction to the cue")
        self.assertEqual(self.current_ids("draft"), [revised])
        self.assertEqual(self.current_ids("blind", reviewer="first"), [blind])
        self.assertEqual(self.current_ids("assisted", reviewer="second"), [])
        self.assertEqual(self.current_ids("adjudication"), [])
        self.assertEqual(self.detail(assisted)["inputs"], [draft])
        self.assertCountEqual(self.detail(final)["inputs"], [assisted, blind])
        with self.assertRaises(ValueError):
            self.record("second", "assisted", inputs=[draft], previous=assisted)
        with self.assertRaises(ValueError):
            self.record("judge", "adjudication", inputs=[assisted, blind], previous=final)
        fresh = self.record("second", "assisted", inputs=[revised], previous=assisted)
        updated = self.record("judge", "adjudication", inputs=[fresh, blind], previous=final)
        self.assertEqual(self.current_ids("adjudication"), [updated])

    def test_blind_edit_reopens_adjudication_and_rejects_previous_from_another_stream(self):
        token = self.packet("first")[0]["token"]
        first = self.record("first", "blind", token=token)
        second = self.record("second", "blind", token=self.packet("second")[0]["token"])
        final = self.record("judge", "adjudication", inputs=[first, second])
        with self.assertRaises(ValueError):
            self.record("first", "blind", token=token, previous=second)
        updated = self.record("first", "blind", token=token, previous=first)
        with self.assertRaises(ValueError):
            self.record("first", "blind", token=token, previous=first)
        self.assertEqual(self.current_ids("blind", reviewer="first"), [updated])
        self.assertEqual(self.current_ids("blind", reviewer="second"), [second])
        self.assertFalse(self.detail(final)["current"])
        self.assertEqual(self.current_ids("adjudication"), [])

    def test_rematching_same_view_requires_fresh_match_revision_and_blind_token(self):
        draft = self.record("proposer")
        token = self.packet("first")[0]["token"]
        blind = self.record("first", "blind", token=token)
        self.match("disputed", 1)
        self.assertFalse(self.detail(draft)["current"])
        self.assertFalse(self.detail(blind)["current"])
        self.match("matched", 2)
        self.assertEqual(self.current_ids("draft"), [])
        self.assertEqual(self.current_ids("blind", reviewer="first"), [])
        with self.assertRaises(ValueError):
            self.record("first", "blind", previous=blind, token=token)
        with self.assertRaises(ValueError):
            self.record("proposer", previous=draft, match=1)
        fresh = self.record("proposer", previous=draft, match=3)
        self.assertEqual(self.current_ids("draft"), [fresh])
        self.assertFalse(self.detail(draft)["current"])
