"""Replay D153–D155 and D161 through synthesis using only synthetic reviews."""

from runway_core import collection, composition, sequence, synthesis
from .test_phase6d_sequence import Fixture, WALK, find_pair, first_span


class SequenceIntegration(Fixture):
    def build(self, middle="0"):
        # The registered gallery starts with C. Its order cannot supply a walk.
        self.prepare("cab")
        self.binary("11" + middle)
        self.pin = self.questions["open"]["pin"]
        self.base = collection.build(self.c, "E", {"open": self.pin})
        self.frequency, = composition.analyze(self.base, {"question": "open"})["results"]

    def ordered(self):
        return sequence.with_orders(self.c, collection.recheck(self.c, self.base))

    def analyze_walk(self, data):
        request = {"questions": ["open"], "scenarios": [WALK]}
        result, = sequence.analyze(data, request)["results"]
        return result

    def verify(self, data, result):
        packet = synthesis.verify(self.c, data, {"results": [self.frequency, result]})
        frequency, walk = packet["results"]
        self.assertEqual(frequency["replay"]["status"], "matched")
        self.assertEqual(frequency["status"], "bounded_draft")
        self.assertEqual(frequency["draft"]["counts"], self.frequency["summary"]["counts"])
        return walk

    def test_new_precedence_resolves_order_without_revising_existing_edge(self):
        self.build()
        ac = self.edge("ac", "a", "c")
        partial = self.ordered()
        old = self.analyze_walk(partial)
        self.assertIsNone(old["summary"]["scenarios"][0]["positions"])
        withheld = self.verify(partial, old)
        self.assertEqual(withheld["replay"]["status"], "matched")
        self.assertIsNone(withheld["draft"])

        ab = self.edge("ab", "a", "b")
        bc = self.edge("bc", "b", "c")
        fresh = self.ordered()
        self.assertFalse(sequence.recheck(self.c, old))
        self.assertEqual(self.verify(fresh, old)["replay"]["status"], "unverified")
        current = self.analyze_walk(fresh)
        self.assertEqual(first_span(current)["positions"], ["a", "b", "c"])
        returned, = first_span(current)["features"]["open"]["returns"]
        self.assertEqual(returned["appearances"], ["b"])
        walk = self.verify(fresh, current)
        self.assertEqual(walk["status"], "bounded_draft")
        self.assertCountEqual(walk["pins"], [self.pin, ac, ab, bc])
        self.assertEqual(walk["counterexamples"], ["b"])

    def test_corrected_order_changes_transitions_but_retains_prevalence(self):
        self.build()
        self.edge("ac", "a", "c")
        self.edge("ab", "a", "b")
        before = self.edge("bc", "b", "c")
        data = self.ordered()
        original = self.analyze_walk(data)
        self.assertEqual(find_pair(first_span(original), "open", "open")["count"], 0)
        saved = self.verify(data, original)

        after = self.edge("bc", "c", "b", previous=1)
        fresh = self.ordered()
        self.assertFalse(sequence.recheck(self.c, original))
        rejected = self.verify(fresh, original)
        self.assertEqual(rejected["replay"]["status"], "unverified")
        self.assertIsNone(rejected["draft"])
        updated = self.analyze_walk(fresh)
        self.assertEqual(first_span(updated)["positions"], ["a", "c", "b"])
        self.assertEqual(find_pair(first_span(updated), "open", "open")["count"], 1)
        walk = self.verify(fresh, updated)
        self.assertIn(after, walk["pins"])
        self.assertNotIn(before, walk["pins"])
        self.assertIn(before, saved["pins"])
        counts = self.frequency["summary"]["counts"]
        self.assertEqual((counts["present"], counts["eligible"]), (2, 3))

    def test_unexamined_middle_is_not_an_interruption(self):
        self.build(middle="?")
        self.chain("abc")
        data = self.ordered()
        result = self.analyze_walk(data)
        rhythm = first_span(result)["features"]["open"]
        self.assertEqual(rhythm["returns"], [])
        gap, = rhythm["spacing"]
        self.assertEqual(gap["kind"], "separated_sightings")
        self.assertEqual(gap["longest_absence_limits"], [0, 1])
        walk = self.verify(data, result)
        self.assertEqual(walk["unresolved"], ["b"])
        self.assertEqual(walk["counterexamples"], [])
        feature = walk["draft"]["measure"]["examined"]["walk"]["features"]["open"]
        self.assertEqual(feature["returns"], [])
        self.assertEqual(feature["unresolved"], 1)
