"""Count recorded work on isolated synthetic ledgers without running the rehearsal."""

from runway_core import evidence, measurement
from tests.phase8_fixture import META, PairFixture
from tests.rehearsal.workload import count
from tests.test_phase4a_visual import EVENT, VisualCase
from tests.test_phase5a_measurement import Fixture, target


class EventWork(PairFixture):
    def test_reused_ids_and_skipped_readings(self):
        self.event("A", {"skirt": "10", "coat": "?-"})
        before = count(self.c, "A")
        expected = dict(sources=1, captures=2, slots=2, views=2, appearances=2, entities=2,
                        targets=2, permission_decisions=0, match_reviews=2, order_reviews=1,
                        visibility_reviews=2, machine_drafts=0, assisted_readings=3,
                        adjudications=3, assisted_contributors=1, adjudication_contributors=1,
                        rosters=2, measurements=2)
        self.assertEqual({key: before[key] for key in expected}, expected)
        self.assertTrue(all(type(n) is int and n >= 0 for n in before.values()))
        self.event("B", {"skirt": "1"})
        changes = self.c.total_changes
        self.assertEqual(count(self.c, "A"), before)
        self.assertEqual(count(self.c, "missing"), dict.fromkeys(before, 0))
        self.assertEqual(self.c.total_changes, changes)
        self.assertFalse(self.c.in_transaction)

    def test_correction_then_recalculation_retain_previous_work(self):
        question = self.event("A", {"skirt": "10"})["questions"]["skirt"]
        before = count(self.c, "A")
        self.revise("A", "skirt", "a", "0")
        revised = count(self.c, "A")
        self.assertEqual(revised, dict(before, assisted_readings=3, assisted_revisions=1,
                                      adjudications=3, adjudication_revisions=1))
        measurement.measure(self.c, "A", "skirt", roster_revision=question["parent"],
                            previous=question["revision"], **META)
        self.assertEqual(count(self.c, "A"), dict(revised, measurements=2, measurement_revisions=1))


class VisualWork(VisualCase):
    def test_partial_run_then_replay_and_explicit_permissions(self):
        self.allow("gallery", "publication", decision="denied")
        self.allow("gallery", "training", decision="unknown")
        self.execute(through="inventory")
        partial = count(self.db, EVENT)
        self.assertEqual(partial["permission_decisions"], 3)
        self.assertEqual((partial["visual_runs"], partial["machine_drafts"]), (1, 0))
        self.execute()
        self.execute()
        complete = dict(partial, machine_drafts=1, draft_contributors=1)
        self.assertEqual(count(self.db, EVENT), complete)


class ReviewWork(Fixture):
    def test_origins_and_unexamined_views(self):
        pin = self.read(stage="assisted", origin="software", unproposed=True)
        self.read(stage="adjudication", origin="software", inputs=[pin])
        for author in ("one", "two"):
            self.read(stage="assisted", author=author, unproposed=True)
        self.read("b", origin="human")
        self.targets(target("a"))
        evidence.assess(self.c, "E", "a-left", "v-a", visibility="unexamined", reviewer="fixture",
                        cue="Pending inspection", limitation="Skipped")
        work = count(self.c, "E")
        self.assertEqual((work["assisted_readings"], work["assisted_contributors"]), (2, 2))
        for key in ("adjudications", "machine_drafts", "visibility_reviews"):
            self.assertEqual(work[key], 0, key)
