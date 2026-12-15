"""One read-only collection snapshot from explicit Phase 5 measurements.

    from runway_core import collection, dependencies
    pins = {"toes": dependencies.measurement("E", revision)}
    dataset = collection.build(db, "E", pins)
    current = collection.recheck(db, dataset)
    q = current["questions"]["toes"]
    report = q["payload"]["reports"][q["scenario"]]

Pass scenarios={"toes": "include"} to choose an existing disputed report.
Each alias keeps the entire measurement.detail record plus its scenario.
rosters[alias] holds the corresponding population detail. Use a member's
slots to join report opportunities to payload inputs by slot_id. Descriptions
can include unaccepted or excluded evidence. Use adjudicated sources and
respect member status, the counting policy and any withheld_reason.

The fingerprint is SHA-256 of the canonical UTF-8 JSON (observations.storage
dump) of the base dataset without fingerprint. It includes historical pins,
both method versions, source versions, alternatives and selected scenarios.
It is a consistency check. It cannot establish approval or accuracy.
Recheck the original before reuse and attach any order evidence afresh.

Run python3 -m runway_core.collection --db WORK build FILE with a JSON
object like this one, substituting the actual event and measurement pin.

    {"event_id":"E","measurements":{"toes":{"namespace":"measurement",
     "event_id":"E","kind":"measurement","revision":2}}}

Add an optional scenarios object keyed by question alias. The recheck
command takes the original build output. FILE may be - for stdin.
"""

from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path

from .. import db as database, dependencies, measurement, observations
from ..observations.storage import atomic, dump, one, text, token

__all__ = ["build", "recheck"]

METHOD = "collection-v1/sha256:" + sha256(Path(__file__).read_bytes()).hexdigest()


def _work_file(path):
    database.check_file(path)
    path = Path(path).resolve()
    if database.is_default_inventory(path):
        raise ValueError("Use a separate work database")
    return path


def _check_database(db):
    for _, name, path in db.execute("PRAGMA database_list"):
        if name == "main" and path:
            _work_file(path)
    if db.execute("PRAGMA read_uncommitted").fetchone()[0]:
        raise ValueError("Collection snapshots require isolated reads")
    # require_current opens a separate transaction. Check the same schema
    # and migration ledger inside this savepoint, including for nested runs.
    scripts = database._scripts()
    if database._version(db, scripts) != len(scripts):
        raise ValueError("Use an existing work database prepared with migrate")


def _request(event_id, measurements, scenarios):
    text(event_id)
    if not isinstance(measurements, Mapping) or not measurements:
        raise ValueError("Supply a nonempty mapping of question aliases to measurement pins")
    if not isinstance(scenarios, Mapping) or set(scenarios) - set(measurements):
        raise ValueError("Choose scenarios only for supplied question aliases")
    request = {}
    for alias, pin in measurements.items():
        text(alias)
        selection = scenarios.get(alias)
        if alias in scenarios:
            text(selection)
        revision = pin.get("revision") if isinstance(pin, dict) else None
        expected = dependencies.measurement(event_id, revision)
        if not isinstance(pin, dict) or pin != expected:
            raise ValueError(f"{alias}: expected a typed measurement pin for this event")
        token(revision)
        request[alias] = (expected, selection)
    return request


def _detail(db, pin):
    item = measurement.detail(db, pin["event_id"], pin["revision"])
    if item["pin"] != pin:
        raise ValueError(f"Expected a {pin['kind']} snapshot in the measurement ledger")
    if not item["current"]:
        raise ValueError(f"Stale {item['kind']} revision {item['revision']}: {item['invalid']}")
    return item


def _question(db, pin, selection):
    event_id = pin["event_id"]
    item = _detail(db, pin)
    data = item["payload"]
    if data["event_id"] != event_id or data["stage"] != "adjudication":
        raise ValueError("Expected an adjudication measurement in this event")
    parent = dependencies.population(event_id, item["parent"])
    if item["parent_pin"] != parent or data["roster_revision"] != item["parent"]:
        raise ValueError("Measurement does not cite its own roster")
    roster = _detail(db, parent)
    frame = roster["payload"]
    text(frame["scope"], frame["level"], frame["question"], frame["methodology"])
    rule = observations.rule(db, frame["feature_id"], frame["rule_revision"])
    definition = rule["definition"]
    if (frame["methodology"] != rule["methodology"] or frame["basis"] not in definition["bases"]
            or frame["target_unit"] != definition["unit"]):
        raise ValueError("Roster scope disagrees with the pinned recording rule")

    reports = data["reports"]
    disputed = any(slot["eligibility"] == "unknown" for slot in frame["slots"])
    if selection is None:
        if disputed:
            raise ValueError("Disputed eligibility requires an explicit scenario")
        selection = "fixed"
    if selection not in reports:
        raise ValueError(f"Unknown scenario {selection!r}")

    # detail checks live dependencies, including reopened reviews. Replay
    # all saved assignments to verify the stored scope and member ledger,
    # including the slot links, exclusions, gaps and withheld calculations.
    scenarios = {name: report["assignment"] for name, report in reports.items()} if disputed else None
    replay = measurement.calculate(db, event_id, item["parent"], scenarios=scenarios)
    if dump(data) != dump(replay):
        raise ValueError("Measurement scope or report ledger differs from the frozen-roster calculation")
    return dict(item, scenario=selection), roster, rule


@atomic
def build(db, event_id, measurements, *, scenarios=None):
    """Read current, compatible measurements for one event in one SQLite snapshot.

    A caller's open transaction remains open and determines the view of
    the database. Otherwise this call takes a new read snapshot. No latest
    revision, alternative assignment, appearance or order is substituted.
    """
    scenarios = {} if scenarios is None else scenarios
    request = _request(event_id, measurements, scenarios)
    _check_database(db)
    event = one(db, "SELECT * FROM evidence_events WHERE event_id=?", (event_id,), "Unknown event")
    appearances = [row[0] for row in db.execute(
        "SELECT appearance_id FROM evidence_appearances WHERE event_id=? ORDER BY appearance_id",
        (event_id,))]
    questions, rosters, rules, assignments = {}, {}, {}, {}
    for alias in sorted(request):
        try:
            question, roster, rule = _question(db, *request[alias])
            report = question["payload"]["reports"][question["scenario"]]
            for target_id, included in report["assignment"].items():
                if assignments.setdefault(target_id, included) != included:
                    raise ValueError(f"Incompatible eligibility scenarios for target {target_id!r}")
        except ValueError as exc:
            raise ValueError(f"{alias}: {exc}") from exc
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError(f"{alias}: malformed measurement ledger") from exc
        questions[alias] = question
        rosters[alias] = roster
        rules[rule["feature_id"]] = rule

    dataset = dict(event_id=event_id, event=event, appearances=appearances, questions=questions,
                   rosters=rosters, rules=rules, assignments=assignments, method=METHOD,
                   limitations=[
                       "Registered appearance IDs are sorted for lookup. No census or order is inferred.",
                       "Each question retains its own roster and scope. Missing opportunities stay unresolved.",
                       "Withheld results and empty denominators supply no prevalence estimate.",
                       "Current review records do not establish independent validation or approval."])
    dataset["fingerprint"] = sha256(dump(dataset).encode("utf-8")).hexdigest()
    return dataset


def recheck(db, dataset):
    """Return a freshly verified base dataset or raise ValueError without repinning.

    Start on a connection without pending work so an older read transaction
    cannot conceal a committed change. Check order extensions separately.
    """
    if db.in_transaction:
        raise ValueError("Recheck needs a fresh read outside any existing transaction")
    if not isinstance(dataset, dict) or not isinstance(dataset.get("questions"), dict):
        raise ValueError("Expected the original collection dataset")
    if "orders" in dataset:
        raise ValueError("Recheck the original base dataset before attaching current orders")
    try:
        pins = {alias: q["pin"] for alias, q in dataset["questions"].items()}
        selections = {alias: q["scenario"] for alias, q in dataset["questions"].items()}
        current = build(db, dataset["event_id"], pins, scenarios=selections)
        if dataset != current or dump(dataset) != dump(current):
            raise ValueError("Dataset or fingerprint differs from current data")
    except (KeyError, TypeError) as exc:
        raise ValueError("Malformed collection dataset") from exc
    return current
