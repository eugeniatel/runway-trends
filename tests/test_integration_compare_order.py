"""D63–68. Recheck order and family assumptions across two synthetic events."""

from runway_core import compare, dependencies, evidence
from .phase8_fixture import PairFixture
from .test_integration_compare import result, spec


class ComparisonSensitivity(PairFixture):
    def plan(self, left, right):
        return dict(left=spec(self.event("A", {"skirt": left})),
                    right=spec(self.event("B", {"skirt": right})),
                    matches={"skirt": dict(left="skirt", right="skirt")})

    def analyze(self, plan, **options):
        return compare.analyze(self.c, dict(plan, analyses=[
            dict(module="measures", request=dict(question="skirt")),
            dict(module="sensitivity", request=dict(question="skirt", **options))]))

    def test_reversing_one_edge_invalidates_the_walk_but_preserves_prevalence(self):
        plan = self.plan("101", "110")

        def edge(key, first, last, previous):
            evidence.record_order(self.c, "A", key, before_view="v-" + first, after_view="v-" + last,
                source_id="studio", locator="urn:synthetic:A", kind="reconciled", reviewer="alignment",
                basis="Synthetic precedence", expected_revision=previous)

        # Keep A's first look fixed so each version admits exactly one order.
        edge("ac", "a", "c", 0)
        unordered = compare.analyze(self.c, plan)
        ordered = dict(plan, left=dict(plan["left"], orders=True), right=dict(plan["right"], orders=True))
        orders = {side: [dict(name="walk", kind="reconciled")] for side in ("left", "right")}
        original = self.analyze(ordered, orders=orders)
        before = result(original, "sensitivity")
        old = before["summary"]["orders"]
        self.assertEqual(old["left"]["scenarios"][0]["run_lengths"], [1, 1])
        self.assertEqual(old["comparisons"][0]["run_count_difference"], -1)
        self.assertIn(dependencies.order("A", "bc", 1), before["pins"])

        edge("bc", "c", "b", 1)
        changes = self.c.total_changes
        with self.assertRaises(ValueError):
            compare.recheck(self.c, original)
        self.assertEqual(compare.recheck(self.c, unordered), unordered)
        revised = self.analyze(ordered, orders=orders)
        self.assertEqual(result(original, "prevalence"), result(revised, "prevalence"))
        after = result(revised, "sensitivity")
        new = after["summary"]["orders"]
        self.assertEqual(new["right"], old["right"])
        self.assertEqual(new["left"]["scenarios"][0]["positions"], list("acb"))
        self.assertEqual(new["left"]["scenarios"][0]["run_lengths"], [2])
        self.assertEqual(new["comparisons"][0]["run_count_difference"], 0)
        self.assertIn(dependencies.order("A", "bc", 2), after["pins"])
        self.assertNotIn(dependencies.order("A", "bc", 1), after["pins"])
        self.assertIn(dependencies.order("B", "bc", 1), after["pins"])
        self.assertEqual(compare.recheck(self.c, revised), revised)
        self.assertEqual(self.c.total_changes, changes)

    def test_named_family_omission_reverses_direction_and_qualifies_the_headline(self):
        plan = self.plan("11100", "11000")
        baseline = compare.analyze(self.c, plan)
        original, = baseline["findings"]["findings"]
        self.assertEqual(original["status"], "differences")
        self.assertEqual(original["contrast"]["difference_pp"], -20)

        # Omit the three positives in A only. B retains its own a, b and c.
        group = {"left": ["a", "b", "c"]}
        draft = self.analyze(plan, families={"repeated_design": group})
        row = result(draft, "sensitivity")
        reduced = row["summary"]["families"]["alternatives"]["repeated_design"]
        self.assertEqual(reduced["omitted"], group)
        self.assertEqual((reduced["left"]["present"], reduced["left"]["eligible"]), (0, 2))
        self.assertEqual(reduced["right"], row["summary"]["right"])
        self.assertEqual(reduced["envelope"]["difference_pp"], 40)
        finding, = draft["findings"]["findings"]
        self.assertEqual(finding["sensitivity_ids"], [row["id"]])
        self.assertEqual(finding["contrast"], original["contrast"])
        self.assertTrue(finding["family_sensitive"])
        self.assertEqual((finding["status"], finding["selection"]), ("inconclusive", "exploratory"))
        self.assertIn("family omission", finding["statement"])
        self.assertNotIn("The right share is lower", finding["statement"])
        self.assertEqual(draft["findings"]["sections"]["differences"], [])
        self.assertEqual(compare.recheck(self.c, draft), draft)
