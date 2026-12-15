"""Cumulative records for one synthetic event, including superseded work.

Setup counts registered sources, captures, slots, subject views, appearances,
observation entities and defined targets. Reviews count permissions granted or
denied, all match and order decisions, and examined target/view assessments.
Visual runs count registered plans, even before they produce machine drafts.
Assisted readings and adjudications require recorded human origin (simulated).
Rosters and measurements count saved snapshots, including recalculations.

Revision counts are subsets with a predecessor. Contributors are distinct
reviewer or author labels within each stage and may recur across stages.
One target can involve several views and readings. Do not sum categories.
This excludes unrecorded effort, blind reviews, audits and unsaved analyses.
It cannot establish time, headcount, reviewer independence or accuracy.
"""

import json

from runway_core.observations.storage import atomic


@atomic
def count(db, event_id):
    """Return flat integer counts for subtraction between rehearsal steps."""
    result = {}
    for name in ("sources", "captures", "slots", "views", "appearances", "targets"):
        result[name] = db.execute(
            f"SELECT count(*) FROM evidence_{name} WHERE event_id=?", (event_id,)).fetchone()[0]
    result["entities"] = db.execute(
        "SELECT count(*) FROM obs_entities WHERE event_id=?", (event_id,)).fetchone()[0]

    for stage, label, table, condition in (
        ("permission", "permission_decisions", "permissions", "decision IN ('allowed','denied')"),
        ("match", "match_reviews", "reviews", "1"),
        ("order", "order_reviews", "orders", "1"),
        ("visibility", "visibility_reviews", "assessments", "visibility <> 'unexamined'"),
    ):
        result[label], result[stage + "_contributors"] = db.execute(
            f"SELECT count(*), count(DISTINCT reviewer) FROM evidence_{table} "
            f"WHERE event_id=? AND {condition}", (event_id,)).fetchone()

    manifests = (json.loads(raw) for raw, in db.execute("SELECT manifest FROM analysis_runs"))
    result["visual_runs"] = sum(m["collection"] == event_id and m["scope"].startswith("visual/")
                                for m in manifests)
    for stage, label, origin in (
        ("draft", "machine_drafts", "machine"),
        ("assisted", "assisted_readings", "human"),
        ("adjudication", "adjudications", "human"),
    ):
        row = db.execute("""
            SELECT count(*), count(previous), count(DISTINCT author)
            FROM obs_readings JOIN obs_revisions USING(event_id, revision_id)
            WHERE event_id=? AND stage=? AND origin=?""", (event_id, stage, origin)).fetchone()
        result[label], result[stage + "_revisions"], result[stage + "_contributors"] = row

    for kind in ("roster", "measurement"):
        row = db.execute("""
            SELECT count(*), count(previous), count(DISTINCT author)
            FROM measurement_snapshots WHERE event_id=? AND kind=?""", (event_id, kind)).fetchone()
        result[kind + "s"], result[kind + "_revisions"], result[kind + "_contributors"] = row
    return result
