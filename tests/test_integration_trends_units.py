"""D36/D44/D66. Inspect the population appropriate to each measured quantity."""

from unittest.mock import patch

from runway_core import evidence, trends, visual
from .phase9_fixture import HistoryFixture
from . import test_integration_trends as examples
from . import test_phase8b_measures as bags


class MeasuredItems(HistoryFixture):
    def bag_plan(self, unit):
        from runway_core import measurement, observations

        self.rules = visual.install_rules(self.c, ["garments", "styling"])["revisions"]
        intake = evidence.intake
        freeze = measurement.freeze_roster

        def bind_items(db, event_id, name, **options):
            # The shared fixture registers the bags before freezing the roster.
            # A physical item count needs an adjudicated boundary for each owner.
            if options["unit"] == "physical_item":
                for binding in options["bindings"]:
                    entity = binding["entity_id"]
                    look = observations.entity(db, event_id, entity)["appearance_id"]
                    args = db, event_id, entity, "garments_independence", "present"
                    fields = dict(value="Independent container", rule_revision=self.rules["garments_independence"],
                                  region="whole", origin="human", method="fixture", reason="Synthetic bag",
                                  evidence=[dict(view_id="v-" + look, match_revision=1, visibility="clear",
                                                 clue="Separate mouth and usable bag body")])
                    review = observations.record(*args, stage="assisted", author="reader",
                                                 unproposed=True, **fields)
                    binding["independence_revision"] = observations.record(
                        *args, stage="adjudication", author="adjudicator", inputs=[review], **fields)
            return freeze(db, event_id, name, **options)

        aliases, events = {}, {}
        for year in (2023, 2024, 2025):
            event = str(year)

            def register(db, packet):
                meta = dict(packet["event"], year=year, house="House",
                            season="PF", line="RTW", positioning="women")
                return intake(db, dict(packet, event=meta))

            records = [("a", "mini"), ("a", "small")]
            if year > 2023:
                records.append(("b", "small"))
            with patch.object(evidence, "intake", register), patch.object(measurement, "freeze_roster", bind_items):
                data = bags.Distributions.describe(self, event, "garments_bag_scale", records,
                                                    unit=unit, value="mini")
            alias, = data["questions"]
            aliases[event] = alias
            events[event] = dict(measurements={alias: data["questions"][alias]["pin"]})
        return dict(houses=["House"], years=[2023, 2024, 2025], gaps=[], events=events,
                    season="PF", line="RTW", positioning="women", selection="Synthetic bags",
                    questions=dict(mini=dict(aliases=aliases)))

    def check_bags(self, unit):
        result = trends.analyze(self.c, self.bag_plan(unit))["results"]["mini"]
        cells = result["panel"]["cells"]["House"]
        first = cells["2023"]
        self.assertEqual(first["status"], "usable", first["reasons"])
        self.assertTrue(first["cautions"])
        self.assertEqual(first["registered"], 2)
        path = result["history"]["houses"]["House"]
        self.assertEqual([p["selected"]["eligible"] for p in path["periods"]], [2, 3, 3])
        self.assertEqual(path["steps"][0]["difference_pp"], -100 / 6)
        self.assertIsNone(result["spread"]["endpoints"]["matched_weighting"]["change"]["pooled_looks"]["bounds_pp"])
        self.assertTrue(any(f["code"] == "roster_coverage" for f in result["robustness"]["flags"]))

    def test_two_bags_on_one_look_count_as_two_items(self):
        self.check_bags("physical_item")

    def test_distinct_bag_targets_do_not_require_one_bag_per_look(self):
        self.check_bags("target")


class EvidenceLimits(HistoryFixture):
    def test_unused_registration_is_distinct_from_a_change_in_contributing_sources(self):
        plan = examples.HistoricalAnalysis.plan(self, {"A": ["11"] * 3, "B": ["10"] * 3})
        original = trends.analyze(self.c, plan)
        evidence.intake(self.c, dict(event=dict(event_id="A-2024"), sources=[
            dict(source_id="extra", medium="document", locator="urn:synthetic:file", version="v2")]))
        with self.assertRaises(ValueError):
            trends.recheck(self.c, original)
        revised = trends.analyze(self.c, plan)
        flags = revised["results"]["skirt"]["robustness"]["flags"]
        self.assertNotIn("source_change", {f["code"] for f in flags})
        self.assertIn("registry_change", {f["code"] for f in flags})
        self.assertEqual(revised["results"]["skirt"]["history"], original["results"]["skirt"]["history"])

    def test_assessment_gap_stays_visible_beside_every_peer_comparison(self):
        assess = evidence.assess

        def selected(db, event, *args, **kwargs):
            if not event.startswith("A-"):
                return assess(db, event, *args, **kwargs)

        with patch.object(evidence, "assess", selected):
            plan = examples.HistoricalAnalysis.plan(self, {"A": ["11"] * 3, "B": ["10"] * 3})
        result = trends.analyze(self.c, plan)["results"]["skirt"]
        self.assertIn("assessment_gap", result["distinctiveness"]["A"]["cautions"])

    def test_one_repeated_design_can_account_for_apparent_emergence(self):
        plan = examples.HistoricalAnalysis.plan(self, {"A": ["000", "100", "110"]})
        question = plan["questions"]["skirt"]
        question["robustness"] = {"families": {"repeat": {"A-2024": ["a"], "A-2025": ["a", "b"]}}}
        result = trends.analyze(self.c, plan)["results"]["skirt"]
        self.assertEqual(result["history"]["houses"]["A"]["pattern"], "emerging_candidate")
        omitted = result["robustness"]["families"]["repeat"]["events"]
        self.assertEqual(omitted["A-2025"]["presence"], "absent")
        self.assertTrue(any(f["code"] == "family_presence" and f["material"]
                            for f in result["robustness"]["flags"]))
        self.assertEqual(result["findings"]["findings"][0]["status"], "inconclusive")
