"""D38/D44 measurement and D42 review preparation on a migrated work database.

Use freeze_roster() before calculate() or measure(). Every write returns a
measurement snapshot revision. Use detail() to inspect payload, current and
invalid, including for historical calculations. Each member links to its
opportunities, exact observation revisions (obs.trace) and evidence matches.
Only the measurement API determines snapshot validity. Never treat a
historical count or an observation result alone as a current population.

For the Phase 2 synthetic example, after installing Phase 3 rules and
registering 'shoe' on 'a', freeze even before observations exist::

    rule = obs.rule(db, "toe_exposure")
    roster = freeze_roster(db, "example", "toes", feature_id="toe_exposure",
        rule_revision=rule["rule_revision"], unit="appearance", level="attribute",
        scope="registered example looks", author="fixture", reason="D20 test",
        bindings=[dict(appearance_id="a", side="left", entity_id="shoe")])
    counts = calculate(db, "example", roster)["reports"]["fixed"]["counts"]

Review work starts with freeze_split(), then freeze_predictions(). For a
shared sample, freeze_joint_predictions() locks all planned tasks at once. Use
review_packet() for opaque tokens only. Operators resolve permitted evidence
via obs.packet_key and register blind readings and human adjudications with
obs.record. Use audit() to compare frozen drafts against those references.
Nothing in this package sends evidence or authenticates contributor identity.
"""
from .audit import audit, objectives, save_audit
from .counts import calculate, measure
from .review import freeze_joint_predictions, freeze_predictions, freeze_split, review_packet
from .roster import freeze_roster
from .storage import detail, history
