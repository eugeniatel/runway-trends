"""Rehearse a correction using only a new temporary store and scripted inputs.

Use a fresh connection between stages so drafts must replay against the
persisted evidence. A successful check is a software result only.
"""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from runway_core import compare, db, dependencies, measurement, synthesis, trends, visual
from . import findings, intake, readings, workload


NEW = "A-2025"
# Five earlier shows in the database, then the new show. Left side marks
# follow the walk. Each right side is closed and undivided.
ARCHIVE = [
    ("A", 2023, "10000", "10000"),
    ("A", 2024, "11000", "11000"),
    ("B", 2023, "00000", "01000"),
    ("B", 2024, "00101", "01100"),
    ("B", 2025, "10001", "10101"),
]
ARRIVAL = ("A", 2025, "11100", "1100?")
REASON = "Simulated reassessment of b's left shoe. A transparent upper encloses the toes."


def _check(ok, message):
    if not ok:
        raise AssertionError(message)


def _open(path, *, create=False):
    conn = db.connect(path, create=create)
    conn.row_factory = sqlite3.Row
    return closing(conn)


def _measure(conn, event, alias, roster, previous=None):
    revision = measurement.measure(
        conn, event, alias, roster_revision=roster, previous=previous,
        author="simulation", reason=REASON if previous else "Count simulated adjudications")
    return dependencies.measurement(event, revision)


def _show(conn, root, rules, show):
    house, year, opening, division = show
    event = intake.register(conn, root, house, year)
    rosters = {}
    for name, feature in readings.FEATURES.items():
        bindings = [dict(target_id=f"{name}-{look}-{side}", entity_id=f"shoe-{look}")
                    for look in readings.LOOKS for side in ("left", "right")]
        rosters[name] = measurement.freeze_roster(
            conn, event, name, feature_id=feature, rule_revision=rules[feature],
            unit="appearance", level="attribute", scope="Synthetic walk", bindings=bindings,
            author="simulation", reason="Declare both sides before seeing the scripted cues")
        empty = measurement.calculate(conn, event, rosters[name])["reports"]["fixed"]
        _check(len(empty["opportunities"]) == 10 and len(empty["members"]) == 5
               and empty["counts"]["unresolved"] == 5, "Expected five unreviewed looks")
    readings.inspect(conn, event, {"open": opening, "split": division}, rules)
    return {name: _measure(conn, event, name, roster) for name, roster in rosters.items()}


def _collection(conn, packet):
    return synthesis.verify(conn, packet["context"], packet["request"])


def _replay(conn, packets):
    draft = packets["collection"]
    _check(_collection(conn, draft) == draft and draft["results"]
           and all(r["replay"]["status"] == "matched" for r in draft["results"]),
           "Could not reproduce collection results")
    compare.recheck(conn, packets["pair"])
    overview = trends.overview(conn, packets["history"])
    for name, question in draft["context"]["questions"].items():
        latest = overview["questions"][name]["houses"]["A"]["latest"]
        counts = draft["profiles"][name]["counts"]
        _check(latest["event_id"] == NEW and latest["pin"] == question["pin"]
               and latest["selected_counts"] == {k: counts[k] for k in latest["selected_counts"]},
               f"Historical overview differs from collection for {name}")
    return overview


def _check_withdrawal(conn, packets):
    # A stale synthesis keeps the submitted proposals for reassessment.
    # The comparison APIs reject reuse of the whole draft.
    replay = _collection(conn, packets["collection"])
    _check(replay["context"] is None and not any(replay["sections"].values()) and replay["results"]
           and all(r["replay"]["status"] == "unverified"
                   and any("Stale measurement" in s for s in r["replay"]["issues"])
                   for r in replay["results"]), "Stale collection findings still supported")
    for check, key in ((compare.recheck, "pair"), (trends.recheck, "history"),
                       (trends.overview, "history")):
        try:
            check(conn, packets[key])
        except ValueError as exc:
            if "Stale measurement" not in str(exc):
                raise
        else:
            raise AssertionError(f"Reused stale {key} in {check.__name__}")


def _correct(conn, rules, pins, packets):
    old = pins[NEW]["open"]["revision"]
    readings.correct(conn, NEW, rules)
    # Test the observation correction by itself before replacing the count.
    stale = measurement.detail(conn, NEW, old)
    _check(stale["invalid"] == ["readings_or_coverage"], "Expected a changed reading")
    _check_withdrawal(conn, packets)
    revised = _measure(conn, NEW, "open", stale["parent"], previous=old)
    retained = measurement.detail(conn, NEW, old)
    _check(retained["superseded_by"] == revised["revision"] and retained["payload"] == stale["payload"],
           "Original count history lost")
    return {**pins, NEW: {**pins[NEW], "open": revised}}


def _packets(conn, pins):
    # JSON round trip matches saving and reopening operator drafts.
    return json.loads(json.dumps(findings.analyze(conn, pins), allow_nan=False))


def _report(before, after, first, last):
    previous, current = before["history"]["datasets"], after["history"]["datasets"]
    changes = [(event, key) for event, data in previous.items()
               for key, question in data["questions"].items()
               if question != current[event]["questions"][key]]
    _check(changes == [(NEW, "open")], "Expected just one revised measurement")
    delta = synthesis.changes(before["collection"], after["collection"], reason=REASON)
    _check(delta["changed_questions"] == ["open"], "Check the revised collection profile")
    _check(first["questions"]["split"] == last["questions"]["split"],
           "The unchanged question has different historical results")

    def inputs(data):
        cells = data[NEW]["questions"]["open"]["payload"]["inputs"]
        return {c["target_id"]: c for c in cells}

    original, revised = inputs(previous), inputs(current)
    target = "open-b-left"
    _check(original.keys() == revised.keys() and [k for k in original if original[k] != revised[k]] == [target],
           "An unintended opening observation changed")
    old, new = original[target], revised[target]
    views = sorted(e["view_id"] for e in new["evidence"])
    _check((old["status"], new["status"]) == ("present", "absent")
           and new["negative_coverage"] and "detail-b" in views, "Check the correction evidence")
    return dict(scope="Synthetic exercise with scripted cues and simulated reviews. "
                      "Work categories overlap. Counts do not measure time, independence or accuracy.",
                before=findings.summary(before), after=findings.summary(after),
                correction=dict(event=NEW, target=target, reason=REASON, views=views,
                                readings=[old["revision_id"], new["revision_id"]],
                                changed_questions=delta["changed_questions"],
                                retained_measurements=sum(len(d["questions"]) for d in previous.values()) - 1,
                                stale_drafts_blocked=["collection", "pair", "history", "overview"]))


def run():
    """Return the checked summary only. No database or data path is accepted."""
    with tempfile.TemporaryDirectory(prefix="runway-rehearsal-") as temp:
        root = Path(temp)
        path = root / "exercise.sqlite"
        with _open(path, create=True) as conn:
            db.migrate(conn)
            installed = visual.install_rules(conn)
            _check(not installed["missing"] and not installed["incompatible"], "Check rule installation")
            rules = installed["revisions"]
            pins = {f"{show[0]}-{show[1]}": _show(conn, root, rules, show) for show in ARCHIVE}
        with _open(path) as conn:
            pins[NEW] = _show(conn, root, rules, ARRIVAL)
            before = _packets(conn, pins)
            initial = workload.count(conn, NEW)
        with _open(path) as conn:
            first = _replay(conn, before)
            current = _correct(conn, rules, pins, before)
            after = _packets(conn, current)
            final = workload.count(conn, NEW)
        with _open(path) as conn:
            last = _replay(conn, after)
            result = _report(before, after, first, last)
            _check(not conn.execute("PRAGMA foreign_key_check").fetchall()
                   and conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok",
                   "Synthetic database failed integrity checks")
        result["workload"] = dict(new_show=initial, correction={
            k: final[k] - n for k, n in initial.items() if final[k] != n})
        return result
