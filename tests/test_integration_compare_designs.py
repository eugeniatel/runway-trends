"""A base design counts once. Its eligible variants can give different answers."""

from runway_core import compare
from . import test_phase8c_patterns as fixtures


class DesignContrasts(fixtures.Scoped):
    def test_any_and_all_can_reverse_the_answer_under_the_same_appearance_counts(self):
        for event in self.pins:
            self.measure(event, "fold", "styling_scrunching", "110", side="left", region="sleeve")
            bases = {"base": "111"} if event == "L" else {"base": "110", "other": "001"}
            for name, marks in bases.items():
                self.measure(event, name, "family_membership", marks, family=name, side="left", region="sleeve")
            for name, marks, parent in (("first", "110", "base"),
                                        ("last", "001", "base" if event == "L" else "other")):
                self.measure(event, name, "family_membership", marks, family=name, parent=parent,
                             side="left", region="sleeve")
        request = fixtures.design_plan({"base": ["first", "last"]}, {"base": ["first"], "other": ["last"]})
        plan = dict(left=dict(event_id="L", measurements=self.pins["L"]),
                    right=dict(event_id="R", measurements=self.pins["R"]),
                    matches={"fold": dict(left="fold", right="fold")},
                    analyses=[dict(module="patterns", request=dict(request, mode=m)) for m in ("any", "all")])
        packet = compare.analyze(self.c, plan)
        self.assertEqual(compare.recheck(self.c, packet), packet)
        first, second = packet["results"]
        self.assertEqual(first["support"], second["support"])
        self.assertEqual(first["counterexamples"], second["counterexamples"])
        findings = {item["id"]: item for item in packet["findings"]["findings"]}
        for row, wording, value in ((first, "at least one eligible variant", "-50"),
                                    (second, "every eligible variant", "+50")):
            item = findings[row["id"]]
            self.assertEqual(item["selection"], "exploratory")
            self.assertIn(wording, item["statement"])
            self.assertIn(value + " percentage points", item["statement"])
            self.assertIn("1/2", item["statement"])
            self.assertIn("base design", item["statement"])
