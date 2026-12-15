"""Synthetic paired events with real evidence, review and measurement ledgers."""

import sqlite3
from string import ascii_lowercase
import unittest

from runway_core import collection, db, dependencies, evidence, measurement, observations

FEATURE = "form_presence"
SCOPE = "All registered synthetic appearances"
META = dict(author="fixture", reason="Synthetic comparison")
STATUS = {"1": "present", "0": "absent", "?": "indeterminate"}


class PairFixture(unittest.TestCase):
    def setUp(self):
        super().setUp()
        self.c = sqlite3.connect(":memory:")
        self.addCleanup(self.c.close)
        self.c.row_factory = sqlite3.Row
        db.migrate(self.c)
        self.rule_revision = observations.install_rules(self.c)[FEATURE]
        self._heads = {}

    def event(self, event_id, traits):
        """Build a new event, e.g. event("E", {"skirt": "11100", "coat": "101?-"}).

        Look IDs restart at a for each event. A dash leaves the reading missing
        even when the view has been assessed as adequate for inspection.
        """
        self.assertTrue(traits)
        size = len(next(iter(traits.values())))
        self.assertGreater(size, 0)
        for marks in traits.values():
            self.assertEqual(len(marks), size)
            self.assertFalse(set(marks) - set("01?-"))
        looks = list(ascii_lowercase[:size])
        looks.extend(f"z-{i:05}" for i in range(len(looks), size))
        source = "urn:synthetic:" + event_id
        packet = dict(event=dict(event_id=event_id, scope=SCOPE, verified_total=size,
                                 total_basis="Synthetic census", sequence_gaps=0,
                                 gap_basis="Complete synthetic walk"),
                      sources=[dict(source_id="studio", medium="photo", locator=source, version="v1")],
                      appearances=[], slots=[], targets=[])
        bindings = []
        for index, look in enumerate(looks, 1):
            packet["appearances"].append(dict(appearance_id=look, walk_id="walk-" + look,
                                              basis="Synthetic appearance"))
            packet["slots"].append(dict(slot_id="slot-" + look, source_id="studio", kind="photo",
                capture_id="capture-" + look, locator=source + ":" + look, ordinal=index,
                views=[dict(view_id="v-" + look, subject_id="wearer", usable=True)]))
            packet["targets"].append(dict(target_id=look, appearance_id=look, feature=FEATURE,
                region="whole", side="unspecified", unit="appearance", eligibility="eligible",
                basis="Synthetic roster", requirement="Inspect all regions for visible forms"))
            bindings.append(dict(target_id=look, entity_id="look-" + look))
        evidence.intake(self.c, packet)
        for look in looks:
            evidence.review(self.c, event_id, "v-" + look, "matched", look, reviewer="alignment",
                            basis="Synthetic walk match", expected_revision=0)
            observations.add_entity(self.c, event_id, look, "look-" + look, "appearance", "Whole look")
            evidence.assess(self.c, event_id, look, "v-" + look, visibility="clear", adequate=True,
                            reviewer="coverage", cue="All synthetic regions visible")
        for left, right in zip(looks, looks[1:]):
            evidence.record_order(self.c, event_id, left + right, before_view="v-" + left,
                after_view="v-" + right, source_id="studio", locator=source, kind="reconciled",
                reviewer="alignment", basis="Synthetic walk order")
        pins = {}
        for name, marks in traits.items():
            roster = measurement.freeze_roster(self.c, event_id, name, feature_id=FEATURE,
                qualifier=name, rule_revision=self.rule_revision, scope=SCOPE, level="attribute",
                unit="appearance", bindings=bindings, **META)
            for look, mark in zip(looks, marks):
                if mark != "-":
                    self.revise(event_id, name, look, mark)
            revision = measurement.measure(self.c, event_id, name, roster_revision=roster, **META)
            pins[name] = dependencies.measurement(event_id, revision)
        return collection.build(self.c, event_id, pins)

    def revise(self, event_id, name, look, mark):
        """Add or replace one synthetic review and adjudication, leaving old measures stale."""
        key = event_id, name, look
        old_review, old_answer = self._heads.get(key, (None, None))
        args = self.c, event_id, "look-" + look, FEATURE, STATUS[mark]
        fields = dict(qualifier=name, rule_revision=self.rule_revision, region="whole",
                      origin="human", method="fixture", reason="Synthetic visible form",
                      evidence=[dict(view_id="v-" + look, match_revision=1,
                                     visibility="clear", clue="Synthetic outline and construction")])
        if mark == "1":
            fields.update(value=name)
        elif mark == "0":
            fields.update(negative_coverage="All relevant synthetic regions inspected")
        else:
            fields.update(missing="Ambiguous construction", alternatives=[name, "Simulated panel"])
        review = observations.record(*args, stage="assisted", author="reader", unproposed=True,
                                     previous=old_review, **fields)
        answer = observations.record(*args, stage="adjudication", author="adjudicator",
                                     previous=old_answer, inputs=[review], **fields)
        self._heads[key] = review, answer
        return answer
