"""D35–38 and D44. Select one closed grid using disposable synthetic histories."""

from copy import deepcopy
from hashlib import sha256
import json
from unittest.mock import patch

from runway_core import collection, dependencies, evidence, measurement, observations
from runway_core.compare import alignment
from runway_core.observations.definitions import DEFINITIONS
from runway_core.observations.storage import dump
from runway_core.trends import selection
from tests.phase8_fixture import FEATURE, META, SCOPE
from tests.phase9_fixture import HistoryFixture


def request(datasets, **changes):
    plan = dict(question="skirt", houses=["H"], years=[2023], season="PF",
                line="RTW", positioning="women", selection="Follow the synthetic line",
                aliases={event: "skirt" for event in datasets}, gaps=[])
    return dict(plan, **changes)


def gap(year, house="H"):
    return dict(house=house, year=year, reason="No historical coverage")


class Selection(HistoryFixture):
    def test_registered_coordinates_and_local_aliases_detached_including_gaps(self):
        first = self.show("H", 2023, {"skirt": "1?-", "coat": "100"}, event_id="Z")
        last = self.show("H", 2025, {"skirt": "00"}, event_id="A")
        last = collection.build(self.c, "A", {"forms": last["questions"]["skirt"]["pin"]})
        datasets = {"Z": first, "A": last}
        years = [2023, 2024, 2025]
        plan = request(datasets, houses=["J", "H"], years=years, aliases={"Z": "skirt", "A": "forms"},
                       gaps=[gap(2024)] + [gap(y, "J") for y in years])
        original = deepcopy((datasets, plan))
        panel = selection.prepare(datasets, plan)
        self.assertEqual(original, (datasets, plan))
        self.assertEqual(panel, json.loads(json.dumps(panel, allow_nan=False)))
        self.assertEqual({k: panel[k] for k in plan}, plan)
        self.assertTrue(panel["limitations"])
        self.assertEqual(list(panel["cells"]), plan["houses"])
        self.assertEqual(list(panel["cells"]["H"]), list(map(str, years)))
        self.assertEqual(dump(panel), dump(selection.prepare(dict(reversed(list(datasets.items()))),
                                                             dict(plan, aliases={"A": "forms", "Z": "skirt"}))))
        for item in plan["gaps"]:
            row = panel["cells"][item["house"]][str(item["year"])]
            self.assertEqual(row, dict(house=item["house"], year=item["year"], event_id=None,
                                       status="missing", reasons=[item["reason"]], cautions=[]))
        for year, event in ((2023, "Z"), (2025, "A")):
            row = panel["cells"]["H"][str(year)]
            alias = plan["aliases"][event]
            self.assertEqual(row["event_id"], event)
            self.assertEqual((row["status"], row["reasons"]), ("usable", []))
            self.assertEqual((row["alias"], row["unit"], row["scenario"]), (alias, "appearance", "fixed"))
            self.assertEqual(row["pin"], datasets[event]["questions"][alias]["pin"])
            self.assertIn("Eligible counts differ", str(row["cautions"]))
        self.assertIn("2 unresolved", str(panel["cells"]["H"]["2023"]["cautions"]))
        panel["aliases"]["Z"] = "coat"
        panel["gaps"][0]["year"] = 2025
        panel["cells"]["H"]["2023"]["pin"].clear()
        self.assertEqual(original, (datasets, plan))

    def test_all_gaps_retain_the_entire_target(self):
        plan = request({}, gaps=[gap(2023), gap(2024)], years=[2023, 2024])
        cells = selection.prepare({}, plan)["cells"]["H"]
        self.assertEqual([c["status"] for c in cells.values()], ["missing", "missing"])

    def test_unresolved_members_stay_with_the_event_even_without_a_point_estimate(self):
        datasets = {"H-2023": self.show("H", 2023, {"skirt": "?-"})}
        row = selection.prepare(datasets, request(datasets))["cells"]["H"]["2023"]
        self.assertEqual(row["status"], "usable")
        self.assertIn("2 unresolved", str(row["cautions"]))
        self.assertIn("1 not examined", str(row["cautions"]))

    def test_strict_finite_request_and_selection_rationale(self):
        plan = request({}, gaps=[gap(2023)])
        for key in plan:
            with self.subTest(missing=key), self.assertRaises(ValueError):
                selection.prepare({}, {k: v for k, v in plan.items() if k != key})
        for invalid in (None, True, [], dict(plan, cutoff=1), dict(plan, cells={}),
                        dict(plan, selection=""), dict(plan, question="skirt "),
                        dict(plan, season=float("nan")), dict(plan, line=" "), dict(plan, positioning=None),
                        dict(plan, houses="H"), dict(plan, houses=("H",)), dict(plan, houses=["H", "H"]),
                        dict(plan, houses=[1]), dict(plan, houses=[], gaps=[]),
                        dict(plan, aliases=[]), dict(plan, gaps={}), dict(plan, gaps=None)):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                selection.prepare({}, invalid)

    def test_consecutive_increasing_registry_years_even_when_only_gaps(self):
        for years in ([], [2023, 2025], [2024, 2023], [2023, 2023], [True], [2023.0],
                      ["2023"], [None], [23], [10000]):
            plan = request({}, years=years, gaps=[gap(y) for y in years])
            with self.subTest(years=years), self.assertRaises(ValueError):
                selection.prepare({}, plan)
        with self.assertRaisesRegex(ValueError, "Season"):
            selection.prepare({}, request({}, season="PF24", gaps=[gap(2023)]))

    def test_no_implicit_or_duplicate_gaps_and_no_unrequested_coordinates(self):
        datasets = {"H-2023": self.show("H", 2023, {"skirt": "0"})}
        valid = gap(2024)
        for gaps in ([], [valid, valid], [valid, gap(2023)], [valid, gap(2025)], [valid, gap(2024, "J")],
                     [dict(valid, reason=" ")], [dict(valid, event_id="X")], [dict(valid, year=2024.0)],
                     [dict(house="H", year=2024)], [dict(valid, house=["H"])], [None]):
            with self.subTest(gaps=gaps), self.assertRaises(ValueError):
                selection.prepare(datasets, request(datasets, years=[2023, 2024], gaps=gaps))

    def test_event_coordinates_are_unique_and_never_inferred_from_id(self):
        data = self.show("J", 2024, {"skirt": "1"}, event_id="H-2023")
        datasets = {"H-2023": data}
        for change in (dict(houses=["H"]), dict(years=[2023]), dict(season="SS"),
                       dict(line="couture"), dict(positioning="men")):
            plan = dict(request(datasets, houses=["J"], years=[2024]), **change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                selection.prepare(datasets, plan)
        datasets["J-2024"] = self.show("J", 2024, {"skirt": "0"})
        with self.assertRaisesRegex(ValueError, "More than one"):
            selection.prepare(datasets, request(datasets, houses=["J"], years=[2024]))

    def test_aliases_and_event_ids_must_match_exactly(self):
        data = self.show("H", 2023, {"skirt": "1"})
        datasets = {"H-2023": data}
        for aliases in ({}, {"H-2023": "coat"}, {"H-2023": ""}, {"H-2023": 1},
                        {"H-2023": "skirt", "extra": "skirt"}, {"Z": "skirt"}):
            with self.subTest(aliases=aliases), self.assertRaises(ValueError):
                selection.prepare(datasets, request(datasets, aliases=aliases))
        for wrong in (None, [data], {"Z": data}, {"H-2023": data, "Z": data}):
            with self.subTest(kind=type(wrong)), self.assertRaises(ValueError):
                selection.prepare(wrong, request(wrong if isinstance(wrong, dict) else {}))

    def test_missing_registered_group_information_is_never_guessed(self):
        for i, field in enumerate(("season", "line", "positioning", "house", "year")):
            event = f"E{i}"
            group = dict(house="H", year=2023, season="PF", line="RTW", positioning="women")
            group[field] = None
            datasets = {event: self.show(**group, traits={"skirt": "1"}, event_id=event)}
            with self.subTest(field=field), self.assertRaises(ValueError):
                selection.prepare(datasets, request(datasets))

    def test_incomplete_or_conflicting_event_totals_are_local_blocks(self):
        years = [2023, 2024, 2025, 2026, 2027]
        metadata = [dict(verified_total=None, expected=2), dict(verified_total=3, sequence_gaps=1),
                    dict(verified_total=1), dict(expected=4), dict(sequence_gaps=None)]
        datasets = {f"H-{y}": self.show("H", y, {"skirt": "10"}, **meta)
                    for y, meta in zip(years, metadata)}
        row = selection.prepare(datasets, request(datasets, years=years))["cells"]["H"]
        for year, key in zip(years, ("No verified total", "Incomplete", "exceed", "expected")):
            cell = row[str(year)]
            self.assertEqual(cell["status"], "blocked")
            self.assertIn(key, str(cell["reasons"]))
            self.assertEqual(cell["pin"]["event_id"], cell["event_id"])
            self.assertEqual((cell["scenario"], cell["unit"], cell["alias"]), ("fixed", "appearance", "skirt"))
        self.assertIn("sequence gaps", str(row["2024"]["reasons"]))
        self.assertEqual(row["2027"]["status"], "usable")
        self.assertIn("Sequence completeness", str(row["2027"]["cautions"]))

    def test_event_scope_presentation_and_limits_remain_visible(self):
        datasets = {"H-2023": self.show("H", 2023, {"skirt": "1"}, format="runway",
                                        exclusions="Exclude other lines", limitations="Only frontal views"),
                    "H-2024": self.show("H", 2024, {"skirt": "1"}, format="lookbook", scope="Highlights")}
        row = selection.prepare(datasets, request(datasets, years=[2023, 2024]))["cells"]["H"]
        for cell in row.values():
            self.assertEqual(cell["status"], "blocked")
            self.assertIn("event scopes", str(cell["reasons"]))
            self.assertIn("format", str(cell["cautions"]))
        self.assertIn("Only frontal views", str(row["2023"]["cautions"]))
        self.assertIn("Exclude other lines", str(row["2023"]["cautions"]))


def rehash(data):
    """Exercise checks deeper than a fingerprint mismatch on a detached copy."""
    data.pop("fingerprint")
    data["fingerprint"] = sha256(dump(data).encode()).hexdigest()
    return data


class Comparability(HistoryFixture):
    def measured(self, event, name="extra", *, scenarios=None, selected=None, **overrides):
        options = dict(feature_id=FEATURE, level="attribute", scope=SCOPE, qualifier="skirt",
                       bindings=[dict(target_id="a", entity_id="look-a")], unit="appearance")
        options.update(overrides)
        rule = observations.rule(self.c, options["feature_id"])
        roster = measurement.freeze_roster(self.c, event, name, rule_revision=rule["rule_revision"],
                                            **options, **META)
        revision = measurement.measure(self.c, event, name, roster_revision=roster,
                                       scenarios=scenarios, **META)
        return collection.build(self.c, event, {"skirt": dependencies.measurement(event, revision)},
                                scenarios={"skirt": selected} if selected else None)

    def register_target(self, year, *, looks="a", **target_changes):
        event = f"H-{year}"
        target = dict(target_id="a", appearance_id="a", feature=FEATURE, region="whole", side="unspecified",
                      unit="appearance", eligibility="eligible", basis="Synthetic roster",
                      requirement="Inspect all regions for visible forms")
        target.update(target_changes)
        evidence.intake(self.c, dict(event=dict(event_id=event, house="H", year=year, season="PF",
            line="RTW", positioning="women", scope=SCOPE, verified_total=len(looks),
            total_basis="Synthetic census", sequence_gaps=0, gap_basis="Synthetic walk"),
            appearances=[dict(appearance_id=k, walk_id=k, basis="Synthetic") for k in looks],
            targets=[target]))
        observations.add_entity(self.c, event, "a", "look-a", "appearance", "Whole look")
        return event

    def select(self, *shows):
        datasets = {show["event_id"]: show for show in shows}
        plan = request(datasets, years=list(range(2023, 2023 + len(shows))))
        return list(selection.prepare(datasets, plan)["cells"]["H"].values())

    def test_all_pairs_including_cross_house_conflicts_even_if_an_event_is_already_blocked(self):
        datasets = {"A": self.show("H", 2023, {"skirt": "0"}, event_id="A"),
                    "B": self.show("H", 2024, {"skirt": "1"}, event_id="B"),
                    "C": self.show("J", 2023, {"coat": "0"}, event_id="C", verified_total=2),
                    "D": self.show("J", 2024, {"skirt": "1"}, event_id="D")}
        plan = request(datasets, houses=["H", "J"], years=[2023, 2024])
        plan["aliases"]["C"] = "coat"
        with patch.object(alignment, "align", wraps=alignment.align) as checker:
            panel = selection.prepare(datasets, plan)
        pairs = {(call.args[0]["event_id"], call.args[1]["event_id"]) for call in checker.call_args_list}
        self.assertEqual(pairs, {("A", "B"), ("A", "C"), ("A", "D"), ("B", "C"), ("B", "D"), ("C", "D")})
        for row in panel["cells"].values():
            for cell in row.values():
                self.assertEqual(cell["status"], "blocked")
                self.assertIn("qualifier", str(cell["reasons"]))
        self.assertIn("Incomplete", str(panel["cells"]["J"]["2023"]["reasons"]))
        self.assertEqual(panel, selection.prepare(dict(reversed(list(datasets.items()))), plan))

    def test_scope_grain_level_and_variant_are_not_inferred_from_equal_aliases(self):
        left = self.show("H", 2023, {"skirt": "0"})
        self.show("H", 2024, {"skirt": "1"})
        for key, value in (("unit", "target"), ("level", "identity"), ("value", "Integrated form"),
                           ("scope", "Another population")):
            other = self.measured("H-2024", key, **{key: value})
            with self.subTest(key=key):
                for cell in self.select(left, other):
                    self.assertEqual(cell["status"], "blocked")
                    self.assertIn(key, str(cell["reasons"]))

    def test_same_form_with_different_target_requirements_and_subject_roles(self):
        left = self.show("H", 2023, {"skirt": "1"})
        event = self.register_target(2024, requirement="Inspect only a front detail")
        observations.add_entity(self.c, event, "a", "wearer", "subject", "Synthetic wearer")
        observations.add_entity(self.c, event, "a", "form", "visible_form", "Panel", subject_id="wearer")
        right = self.measured(event, bindings=[dict(target_id="a", entity_id="form")])
        for cell in self.select(left, right):
            self.assertEqual(cell["status"], "blocked")
            self.assertIn("target roles", str(cell["reasons"]))
            self.assertIn("participant roles", str(cell["reasons"]))

    def test_all_unbound_first_event_cannot_bridge_later_incompatible_roles(self):
        first = self.measured(self.register_target(2023), bindings=[])
        second = self.show("H", 2024, {"skirt": "1"})
        event = self.register_target(2025)
        observations.add_entity(self.c, event, "a", "person", "subject", "Synthetic wearer")
        observations.add_entity(self.c, event, "a", "form", "visible_form", "Panel", subject_id="person")
        third = self.measured(event, bindings=[dict(target_id="a", entity_id="form")])
        a, b, c = self.select(first, second, third)
        self.assertEqual([a["status"], b["status"], c["status"]], ["blocked"] * 3)
        self.assertIn("bound", str(a["reasons"]))
        self.assertIn("participant roles", str(b["reasons"]))
        self.assertIn("participant roles", str(c["reasons"]))

    def test_attribution_cannot_supply_a_visible_observation_even_alone(self):
        self.show("H", 2023, {"skirt": "0"})
        claim = observations.add_claim(self.c, "H-2023", "notes", scope="appearance", source_id="studio",
            locator="urn:synthetic:notes", statement="Synthetic skirt claim", appearance_id="a", **META)
        args = self.c, "H-2023", "look-a", FEATURE, "present"
        fields = dict(qualifier="skirt", rule_revision=self.rule_revision, region="whole",
                      basis="claim", claims=[claim], method="fixture", origin="human",
                      reason="Synthetic statement", value="skirt")
        review = observations.record(*args, stage="assisted", author="reader", unproposed=True, **fields)
        observations.record(*args, stage="adjudication", author="reviewer", inputs=[review], **fields)
        reported = self.measured("H-2023", basis="claim")
        self.assertEqual(reported["questions"]["skirt"]["payload"]["reports"]["fixed"]["counts"]["present"], 1)
        only, = self.select(reported)
        self.assertEqual(only["status"], "blocked")
        self.assertIn("source claims", str(only["reasons"]))
        for cell in self.select(reported, self.show("H", 2024, {"skirt": "1"})):
            self.assertEqual(cell["status"], "blocked")
            self.assertIn("basis", str(cell["reasons"]))

    def test_incomplete_measurement_frame_is_separate_from_unresolved_members(self):
        event = self.register_target(2023, looks="ab")
        restricted = self.measured(event, unit="target")
        cell, = self.select(restricted)
        self.assertEqual(cell["status"], "blocked")
        self.assertIn("lacks roster members", str(cell["reasons"]))
        complete = self.measured(event, "all", unit="appearance")
        cell, = self.select(complete)
        self.assertEqual(cell["status"], "usable")
        self.assertIn("2 not examined", str(cell["cautions"]))

    def test_empty_eligible_alternative_blocks_even_if_selected_scenario_is_nonempty(self):
        event = self.register_target(2023, eligibility="unknown")
        data = self.measured(event, unit="target", scenarios={"in": {"a": True}, "out": {"a": False}},
                             selected="in")
        cell, = self.select(data)
        self.assertEqual((cell["status"], cell["scenario"]), ("blocked", "in"))
        self.assertIn("'out' has an empty eligible population", str(cell["reasons"]))
        self.assertIn("alternatives", str(cell["cautions"]))

    def test_usable_target_rosters_keep_each_local_eligibility_choice(self):
        shows = []
        for year, choice in ((2023, "in"), (2024, "out")):
            event = self.register_target(year, looks="ab", eligibility="unknown")
            evidence.intake(self.c, dict(event=dict(event_id=event), targets=[dict(
                target_id="b", appearance_id="b", feature=FEATURE, unit="appearance", region="whole",
                side="unspecified", eligibility="eligible", basis="Synthetic roster",
                requirement="Inspect all regions for visible forms")]))
            observations.add_entity(self.c, event, "b", "look-b", "appearance", "Whole look")
            shows.append(self.measured(event, unit="target", selected=choice,
                bindings=[dict(target_id=k, entity_id="look-" + k) for k in "ab"],
                scenarios={"in": {"a": True}, "out": {"a": False}}))
        cells = self.select(*shows)
        self.assertEqual([(c["status"], c["unit"], c["scenario"]) for c in cells],
                         [("usable", "target", "in"), ("usable", "target", "out")])
        self.assertIn("excluded opportunities", str(cells[1]["cautions"]))
        self.assertIn("Eligible counts differ", str(cells[0]["cautions"]))

    def test_reject_rewritten_alternative_and_spurious_fixed_population_scenario(self):
        event = self.register_target(2023, eligibility="unknown")
        data = self.measured(event, unit="target", scenarios={"in": {"a": True}, "out": {"a": False}},
                             selected="in")
        data["questions"]["skirt"]["payload"]["reports"]["out"]["counts"]["eligible"] = 1
        with self.assertRaisesRegex(ValueError, "alternative"):
            self.select(rehash(data))
        fixed = self.show("H", 2023, {"skirt": "1"}, event_id="other")
        reports = fixed["questions"]["skirt"]["payload"]["reports"]
        reports["extra"] = deepcopy(reports["fixed"])
        with self.assertRaisesRegex(ValueError, "disputed eligibility"):
            self.select(rehash(fixed))

    def test_reject_non_integer_or_unsubstantiated_event_counts_in_detached_records(self):
        data = self.show("H", 2023, {"skirt": "1"})
        for field, value in (("expected", 1.0), ("verified_total", True), ("total_basis", None),
                             ("sequence_gaps", -1), ("gap_basis", None), ("year", 2023.0)):
            other = deepcopy(data)
            other["event"][field] = value
            other["rosters"]["skirt"]["payload"]["population"]["event"][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.select(rehash(other))

    def test_local_family_cannot_supply_cross_event_identity(self):
        self.show("H", 2023, {"skirt": "1"})
        observations.add_family(self.c, "H-2023", "local", scope="top", principle="Synthetic line")
        data = self.measured("H-2023", feature_id="family_membership", qualifier="", family_id="local",
                             bindings=[], level="family")
        cell, = self.select(data)
        self.assertEqual(cell["status"], "blocked")
        self.assertIn("Family membership", str(cell["reasons"]))

    def test_method_versions_checked_across_events_and_for_singletons(self):
        left = self.show("H", 2023, {"skirt": "0"})
        right = self.show("H", 2024, {"skirt": "0"})
        for group in (None, "rosters", "questions"):
            other = deepcopy(left)
            record = other[group]["skirt"] if group else other
            record["method"] = "incompatible"
            rehash(other)
            with self.subTest(group=group):
                self.assertEqual(self.select(other)[0]["status"], "blocked")
                for cell in self.select(other, right):
                    self.assertEqual(cell["status"], "blocked")
                    self.assertIn("method versions", str(cell["reasons"]))

    def test_different_definition_and_edition_even_with_consistent_local_snapshots(self):
        left = self.measured(self.register_target(2023), unit="target")
        revision = dict(DEFINITIONS[FEATURE], required_evidence="A different diagnostic cue")
        observations.define_rule(self.c, FEATURE, revision, previous=self.rule_revision,
                                 methodology="Synthetic edition", **META)
        right = self.measured(self.register_target(2024), unit="target")
        for cell in self.select(left, right):
            self.assertEqual(cell["status"], "blocked")
            self.assertIn("definition", str(cell["reasons"]))
            self.assertIn("methodology", str(cell["reasons"]))
        self.assertIn("withheld", str(self.select(left, right)[1]["reasons"]))

    def test_invalid_even_for_singletons_typed_pins_staleness_and_counts(self):
        data = self.show("H", 2023, {"skirt": "0"})
        for path, value in (("pin.namespace", "observation"), ("pin.kind", "roster"),
                            ("pin.revision", True), ("pin.event_id", "another"),
                            ("current", False), ("scenario", "unknown"),
                            ("payload.reports.fixed.counts.present", 1)):
            other = deepcopy(data)
            node = other["questions"]["skirt"]
            *parents, key = path.split(".")
            for parent in parents:
                node = node[parent]
            node[key] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.select(rehash(other))
        with self.assertRaises(ValueError):
            self.select(dict(data, fingerprint="broken"))
