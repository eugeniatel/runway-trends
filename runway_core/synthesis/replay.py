"""Read-only D45/D178 checks. Only fresh work-database context reaches a producer."""

from hashlib import sha256
from importlib import import_module
import json

from .. import dependencies
from ..observations.storage import dump, text, token


PRODUCERS = ("composition", "cooccurrence", "sequence", "families", "discovery")
CASES = ("support", "counterexamples", "unresolved")


def snapshot(value):
    """Reject type coercion, nonfinite values and non-string keys. Detach user inputs."""
    try:
        result = json.loads(dump(value).encode("utf-8"))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Expected finite JSON") from exc
    if result != value:
        raise ValueError("Expected JSON objects, arrays and scalars")
    return result


def digest(value):
    return sha256(dump(value).encode()).hexdigest()


def distinct_ids(items):
    if not isinstance(items, list):
        raise ValueError("Expected an array of identifiers")
    text(*items)
    if len(set(items)) != len(items):
        raise ValueError("Duplicate identifier")
    return set(items)


def _module(name):
    if name not in (*PRODUCERS, "collection"):
        raise ValueError("Unrecognized analysis module")
    return import_module(".." + name, __package__)


def fresh_context(db, dataset):
    """Reconstruct every alias and scenario, including opportunities missing an answer."""
    # collection.build checks work-file isolation, typed pins, rule versions,
    # live dependencies and the full recalculation of every Phase 5 report.
    questions = dataset["questions"]
    pins = {alias: q["pin"] for alias, q in questions.items()}
    choices = {alias: q["scenario"] for alias, q in questions.items()}
    fresh = _module("collection").build(db, dataset["event_id"], pins, scenarios=choices)
    if "transitions" in dataset:
        transitions = [record["pin"] for record in dataset["transitions"]]
        fresh = _module("families").with_transitions(db, fresh, transitions)
        if dump(fresh["transitions"]) != dump(dataset["transitions"]):
            raise ValueError("Styling transition context changed")
    if "orders" in dataset:
        fresh = _module("sequence").with_orders(db, fresh)
        if "orders" not in fresh or dump(fresh["orders"]) != dump(dataset["orders"]):
            raise ValueError("Order context changed. Reassess positions and neighbors")
    for key in sorted(fresh.keys() & dataset.keys()):
        if dump(fresh[key]) != dump(dataset[key]):
            raise ValueError("Collection context changed for " + key)
    # Ignore all caller extensions. Only the rebuilt dataset enters the replay.
    return snapshot(fresh)


def _check_pin(db, event, pin):
    from .. import measurement, observations
    from ..dependencies import ledger

    ledger._validate(event, pin)
    if pin["namespace"] == "evidence":
        # A disputed edge can be part of a comparison. Only the sequence
        # procedure can say which alternatives it examined.
        _, invalid = ledger._evidence(db, pin, "reference")
        if invalid:
            raise ValueError("Stale evidence pin")
    else:
        provider = measurement if pin["namespace"] == "measurement" else observations
        item = provider.detail(db, event, pin["revision"])
        if item["pin"] != pin or not item["current"]:
            raise ValueError("Stale or mistyped dependency")


def check_result(data, item):
    """Check the shared envelope. Roles can overlap for different units in one look."""
    text(item["id"], item["kind"], item["module"])
    if item["module"] not in PRODUCERS:
        raise ValueError("Unknown producer. No replay permitted")
    if not isinstance(item["request"], dict) or not isinstance(item["summary"], dict):
        raise ValueError("Request and summary must be objects")
    event = data["event_id"]
    if item.get("event_id", event) != event:
        raise ValueError("Wrong event")
    looks = set(data["appearances"])
    for field in CASES:
        if distinct_ids(item[field]) - looks:
            raise ValueError("Unknown appearance in " + field)
    aliases = distinct_ids(item["question_ids"])
    if not aliases or aliases - data["questions"].keys():
        raise ValueError("Missing or unknown measurement questions")
    pins = item["pins"]
    if not isinstance(pins, list) or not all(isinstance(p, dict) for p in pins):
        raise ValueError("Expected typed dependencies")
    for pin in pins:
        token(pin["revision"])
        if pin["event_id"] != event:
            raise ValueError("Foreign dependency pin")
    for alias in sorted(aliases):
        q = data["questions"][alias]
        token(q["pin"]["revision"])
        if (q["pin"] != dependencies.measurement(event, q["pin"]["revision"])
                or q["pin"] not in pins):
            raise ValueError("Missing or mistyped measurement dependency")
        if q["current"] is not True or q["payload"]["stage"] != "adjudication":
            raise ValueError("Needs current adjudicated measurements")
        if q["scenario"] not in q["payload"]["reports"]:
            raise ValueError("Missing scenario")
    if (item["module"] == "sequence" or any(p.get("kind") == "order" for p in pins)):
        if "orders" not in data:
            raise ValueError("Order-dependent replay requires sequence.with_orders")


def _check_prevalence(data, row):
    """Cross-check the exact D44 unit ledger independently of producer formatting."""
    alias, = row["question_ids"]
    q = data["questions"][alias]
    report = q["payload"]["reports"][q["scenario"]]
    if dump(row["summary"]["counts"]) != dump(report["counts"]):
        raise ValueError("Prevalence summary disagrees with the measurement")
    expected = {k: set() for k in CASES}
    for member in report["members"]:
        status = member["status"]
        if status == "not_applicable":
            continue
        role = "unresolved"
        if not report["withheld_reason"]:
            role = {"present": "support", "absent": "counterexamples"}.get(status, role)
        expected[role].add(member["appearance_id"])
    if any(set(row[k]) != expected[k] for k in CASES):
        raise ValueError("Prevalence cases disagree with adjudicated members")


def dispatch(data, module, request):
    """Dispatch once per distinct request. Never import a path supplied in JSON."""
    if module not in PRODUCERS:
        raise ValueError("Unknown producer")
    output = snapshot(_module(module).analyze(snapshot(data), snapshot(request)))
    if (output["event_id"] != data["event_id"] or not isinstance(output["results"], list)
            or not isinstance(output["limitations"], list)
            or not all(isinstance(x, str) for x in output["limitations"])):
        raise ValueError("Invalid replay envelope")
    distinct_ids([row["id"] for row in output["results"]])
    for row in output["results"]:
        if row["module"] != module or dump(row["request"]) != dump(request):
            raise ValueError("Producer returned another request")
    return output


def failure(exc):
    if isinstance(exc, ImportError):
        return "Required analysis module unavailable for replay"
    return type(exc).__name__ + " during recheck. " + str(exc)


INVALID = (ValueError, TypeError, KeyError, IndexError, OverflowError, ImportError, AttributeError)


class Replay:
    """One SQLite snapshot and a per-call log including unselected producer results."""

    def __init__(self, db, data):
        self.db = db
        self.data = data
        self.log = {}
        self.error = None
        self.checked = set()
        if db is None:
            self.error = "No work database. Measurement pins and analysis are unverified"
        else:
            try:
                self.data = fresh_context(db, data)
            except INVALID as exc:
                self.error = failure(exc)

    def check(self, proposal):
        audit = dict(status="unverified", issues=[], differences={}, run=None, pending_context=False)
        try:
            check_result(self.data, proposal)
            if self.error:
                audit["pending_context"] = self.db is None
                audit["issues"].append(self.error)
                if proposal["module"] == "composition" and proposal["kind"] == "prevalence":
                    # Even an untrusted snapshot can reveal a contradiction.
                    _check_prevalence(self.data, proposal)
                return audit
            module, request = proposal["module"], proposal["request"]
            run = audit["run"] = digest([module, request])
            if run not in self.log:
                record = self.log[run] = dict(module=module, request=request, selected=[])
                try:
                    record["output"] = dispatch(self.data, module, request)
                except INVALID as exc:
                    record["error"] = failure(exc)
            record = self.log[run]
            if "error" in record:
                audit["issues"].append(record["error"])
                return audit
            output = record["output"]
            row = next((r for r in output["results"] if r["id"] == proposal["id"]), None)
            if row is None:
                audit["issues"].append("Proposed ID missing from fresh replay")
                return audit
            # Canonical JSON comparison distinguishes true/1 and 1/1.0.
            if dump(row) != dump(proposal):
                audit["differences"] = differences(row, proposal)
                audit["issues"].append("Fresh result differs from proposed evidence or numbers")
                return audit
            if row["module"] == "composition" and row["kind"] == "prevalence":
                _check_prevalence(self.data, row)
            for pin in row["pins"]:
                key = dump(pin)
                if key not in self.checked:
                    _check_pin(self.db, self.data["event_id"], pin)
                    self.checked.add(key)
            record["selected"].append(row["id"])
            audit["status"] = "matched"
        except INVALID as exc:
            audit["pending_context"] = False
            audit["issues"].append(failure(exc))
        return audit

    def finish(self):
        for record in self.log.values():
            if "output" in record:
                used = set(record["selected"])
                record["omitted"] = [r["id"] for r in record["output"]["results"]
                                     if r["id"] not in used]
        return self.log


def differences(expected, submitted):
    """Show membership errors even when all displayed totals agree."""
    def changed(a, b):
        return sorted(k for k in a.keys() | b.keys()
                      if k not in a or k not in b or dump(a[k]) != dump(b[k]))

    diff = dict(fields=changed(expected, submitted),
                summary_fields=changed(expected["summary"], submitted["summary"]))
    for key in CASES:
        first, second = set(expected[key]), set(submitted[key])
        if first != second:
            diff[key] = dict(missing=sorted(first - second), extra=sorted(second - first))
    return diff
