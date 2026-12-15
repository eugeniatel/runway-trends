"""Read a common freeze and current review heads, including off-roster questions."""

from collections import defaultdict
from itertools import combinations

from ... import dependencies as dep, measurement, observations as obs
from ...measurement.procedures import VERSION
from ...measurement.roster import current_reviews, review_gap
from ...observations.storage import text, token
from ...observations.support import check_blind

OBJECT = "garments_independence"
ATTACHMENT = "attachment"
TASK = ("feature_id", "qualifier", "family_id", "basis")
LOCATION = ("appearance_id", "entity_id", "region", "side", "state_id")


def fields(row, keys):
    return tuple(row[k] for k in keys)


def revision(pin, event, prediction=False):
    if not isinstance(pin, dict):
        raise ValueError("Expected a typed pin")
    key = pin.get("revision")
    token(key)
    expected = dep.measurement(event, key, kind="predictions") if prediction else dep.observation(event, key)
    if pin != expected:
        raise ValueError("Wrong pin, kind or event")
    return key


def freeze(db, event, pins):
    text(event)
    if not isinstance(pins, list) or not pins:
        raise ValueError("Supply a nonempty list of prediction pins")
    tasks = {}
    common = ("partition", "selection", "appearances", "joint_split_revisions", "prior_revision",
              "evaluation_permissions", "captures", "families")
    for pin in pins:
        key = revision(pin, event, True)
        item = measurement.detail(db, event, key)
        if not item["current"] or item["pin"] != pin:
            raise ValueError(f"Expected current predictions, invalid reasons {item['invalid']}")
        frozen = item["payload"]
        if key in tasks or item["parent"] not in frozen["joint_split_revisions"]:
            raise ValueError("Duplicate or unrelated prediction")
        if tasks and fields(frozen, common) != fields(first, common):
            raise ValueError("Use one joint freeze and partition")
        plan = measurement.detail(db, event, item["parent"])["payload"]
        roster = measurement.detail(db, event, frozen["roster_revision"])["payload"]
        if not tasks:
            first, split = frozen, plan
        if (frozen["procedure"]["version"] != VERSION or plan["procedure"] != frozen["procedure"]
                or plan["method"] != frozen["method"]):
            raise ValueError("Incompatible prediction procedure")
        tasks[key] = dict(pin=item["pin"], method=item["method"], split=item["parent_pin"],
                          frozen=frozen, roster=roster)
    return tasks, split


def packet(db, event, look, reviewer, frozen):
    check_blind(db, event, look, reviewer)
    # Recheck every token's current match and derivative rights. Drop locators.
    rows = obs.packet_key(db, event, look, reviewer=reviewer)
    if any(r["source_id"] not in frozen["evaluation_permissions"] for r in rows):
        raise ValueError("Reviewer used evidence outside the permitted packet")
    return {r["token"]: (r["view_id"], r["match_revision"]) for r in rows}


def _record(item):
    keep = ("pin", "author", "origin", "stage", "method", "methodology", "rule_revision",
            "reason", "status", "value", "alternatives", "missing", "uncertainty",
            "negative_coverage", "entity_kind", "subject_id", "pins", "current", "invalid")
    citations = ("view_id", "match_revision", "source_id", "capture_id", "state_id",
                 "role", "visibility", "side", "clue", "limitation")
    return dict({k: item[k] for k in TASK + LOCATION + keep},
                participants=[p["entity_id"] for p in item["participants"]],
                evidence=[{k: e[k] for k in citations} for e in item["evidence"]])


def reviews(db, event, frozen, plan, matcher):
    """Discover cases from SQLite before considering operator links or declarations."""
    looks = set(frozen["appearances"])
    views = {(v["appearance_id"], v["view_id"], v["match_revision"]) for v in plan["views"]
             if v["status"] == "matched" and v["usable"] != 0}
    authors = {(look, author) for look, author in db.execute("""
        SELECT r.appearance_id,h.author FROM obs_readings r
        JOIN obs_revisions h USING(event_id,revision_id)
        WHERE r.event_id=? AND r.stage='draft'""", (event,)) if look in looks}
    readers = {(look, name) for look, name in db.execute("""
        SELECT DISTINCT appearance_id,reviewer FROM obs_blind_views WHERE event_id=?""",
        (event,)) if look in looks}
    if any(name == matcher for _, name in readers):
        raise ValueError("Matcher must be separate from blind readers")
    for look in frozen["appearances"]:
        try:
            check_blind(db, event, look, matcher)
        except ValueError as exc:
            raise ValueError("Matcher already contributed to the held-out look") from exc
    packets = {pair: packet(db, event, *pair, frozen) for pair in sorted(readers)}
    cases = defaultdict(list)
    records = {}
    heads = db.execute("""SELECT r.appearance_id,r.revision_id
        FROM obs_readings r JOIN obs_heads h USING(event_id,revision_id)
        WHERE r.event_id=? AND r.basis='visual' AND r.stage<>'draft'
        ORDER BY r.revision_id""", (event,))
    for look, key in heads:
        if look not in looks:
            continue
        item = obs.detail(db, event, key)
        author, stage = item["author"], item["stage"]
        if key <= frozen["prior_revision"] or author == matcher:
            raise ValueError("Require post-freeze reviews and a separate matcher")
        if stage == "blind" and (look, author) not in packets:
            packets[look, author] = packet(db, event, look, author, frozen)
        if stage == "adjudication" and (look, author) in authors:
            raise ValueError("A draft contributor cannot adjudicate their own appearance")
        if stage != "assisted" and item["origin"] != "human":
            raise ValueError("Blind readings and adjudications require human origin")
        for e in item["evidence"]:
            view = e["view_id"], e["match_revision"]
            if ((look, *view) not in views or e["source_id"] not in frozen["evaluation_permissions"]
                    or (stage == "blind" and packets[look, author].get(e["token"]) != view)):
                raise ValueError("Evidence does not belong to the frozen reviewer packet")
        records[key] = _record(item)
        cases[fields(item, TASK + LOCATION)].append(key)

    references = []
    for scope, keys in cases.items():
        blind = [k for k in keys if records[k]["stage"] == "blind"]
        adjudication = next((k for k in keys if records[k]["stage"] == "adjudication"), None)
        issue = "missing_adjudication"
        if adjudication is not None:
            item = records[adjudication]
            pins = [revision(p, event) for p in item["pins"]]
            if item["current"] and (not pins or not set(pins) <= set(blind)):
                raise ValueError("Adjudication must cite only post-freeze blind readings")
            issue = (review_gap(pins, current_reviews(db, event, item)) if item["current"]
                     else "stale_adjudication")
        if any(not records[k]["current"] for k in keys):
            issue = "stale_reading"
        if any(records[k]["stage"] == "assisted" for k in keys):
            issue = "assisted_review"
        disagreements = [[records[i]["pin"], records[j]["pin"]] for i, j in combinations(blind, 2)
                         if fields(records[i], ("status", "value")) != fields(records[j], ("status", "value"))]
        row = records[keys[0]]
        references.append(dict(zip(TASK + LOCATION, scope), entity_kind=row["entity_kind"],
                               participants=row["participants"], readings=[records[k]["pin"] for k in keys],
                               adjudication=records[adjudication]["pin"] if adjudication else None,
                               status=records[adjudication]["status"] if not issue else None,
                               issue=issue, disagreements=disagreements))
    return packets, records, references
