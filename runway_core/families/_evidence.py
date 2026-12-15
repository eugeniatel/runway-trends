"""Join a selected D44 report to its own frozen cells. No lookup by row order."""

from hashlib import sha256
import json
from pathlib import Path

from .. import dependencies
from ..observations.storage import dump, text, token


METHOD = "families-v1/sha256:" + sha256(dump({
    path.name: sha256(path.read_bytes()).hexdigest()
    for path in Path(__file__).resolve().parent.glob("*.py")
}).encode()).hexdigest()
RESOLVED = {"present", "absent"}


def snapshot(obj):
    try:
        value = json.loads(dump(obj))
    except (TypeError, ValueError, RecursionError) as exc:
        raise ValueError("Expected finite JSON") from exc
    if value != obj:
        raise ValueError("Use JSON arrays and string keys")
    return value


def mapping(obj):
    if not isinstance(obj, dict) or not obj:
        raise ValueError("Expected a nonempty mapping")
    text(*obj)
    return obj


def scope(row):
    return tuple(row.get(k) for k in ("appearance_id", "subject_id", "entity_id", "entity_kind",
                                       "region", "side", "state_id")) + (tuple(row.get("participants", [])),)


def _index(rows, key):
    indexed = {}
    for row in rows:
        text(row[key])
        if row[key] in indexed:
            raise ValueError("Duplicate " + key)
        indexed[row[key]] = row
    return indexed


class Question:
    """A member supplies one trait answer. A slot may separately describe a part."""

    def __init__(self, event, looks, question):
        data, pin, choice = (question[k] for k in ("payload", "pin", "scenario"))
        text(choice)
        token(pin["revision"])
        if (pin != dependencies.measurement(event, pin["revision"])
                or question.get("kind", "measurement") != "measurement"
                or question.get("event_id", event) != event
                or question.get("revision", pin["revision"]) != pin["revision"]
                or question.get("invalid")
                or data["event_id"] != event or question["current"] is not True
                or data["stage"] != "adjudication" or data["basis"] != "visual"
                or choice not in data["reports"]):
            raise ValueError("Expected a current visual measurement and selected adjudicated scenario")
        self.data, self.pin = data, pin
        report = data["reports"][choice]
        policy = data["policy"]
        self.withheld = (report["withheld_reason"] or report["counts"].get("withheld_reason")
                         or policy["withheld_reason"])
        self.members = _index(report["members"], "unit_id")
        self.rows = _index(data["inputs"], "slot_id")
        self.opps = _index(report["opportunities"], "slot_id")
        self.targets = _index([r for r in self.rows.values() if r["target_id"] is not None], "target_id")
        self.by_scope = {}
        self.at = {}
        for unit, member in self.members.items():
            if member["appearance_id"] not in looks or not member["slots"]:
                raise ValueError("Out of scope or empty member")
            active = []
            for slot in member["slots"]:
                row, opp = self.rows[slot], self.opps[slot]
                if (slot in self.at or row["appearance_id"] != member["appearance_id"]
                        or scope(row) != scope(opp) or row["stage"] != "adjudication"
                        or any(row[k] != opp[k] for k in ("revision_id", "target_id", "source"))
                        or any(row[k] != data[k] for k in ("feature_id", "basis", "qualifier", "family_id"))):
                    raise ValueError("Mismatched or reused measurement cell")
                self.at[slot] = unit
                if row["eligibility"] == "unknown":
                    included = report["assignment"][row["target_id"]]
                    if type(included) is not bool or included == bool(opp["exclusion"]):
                        raise ValueError("Membership contradicts selected eligibility scenario")
                if row["eligibility"] == "excluded" and opp["exclusion"] != "roster":
                    raise ValueError("Excluded candidate entered the selected population")
                if opp["exclusion"]:
                    if opp["status"] != "not_applicable":
                        raise ValueError("Excluded evidence")
                    continue
                if row["status"] != opp["status"] or row["value"] != opp["value"]:
                    raise ValueError("Inconsistent opportunity")
                if row["source"] == "adjudication":
                    token(row["revision_id"])
                    if (row["origin"] != "human" or row["rule_revision"] != data["rule_revision"]
                            or not row["review_pins"] or sorted(row["review_pins"]) != row["current_review_pins"]
                            or (row["status"] == "absent" and not row["negative_coverage"])):
                        raise ValueError("Missing human adjudication, review or negative evidence")
                elif row["status"] != "not_examined":
                    raise ValueError("Unreviewed description")
                active.append(opp["trait_status"])
            if member["status"] in RESOLVED and member["status"] not in active:
                raise ValueError("Member has no eligible support")
            key = self.scope_key(unit)
            if all(x[2] for x in key):
                if key in self.by_scope:
                    raise ValueError("Ambiguous measurement scope")
                self.by_scope[key] = unit
        if self.rows.keys() != self.at.keys() or self.rows.keys() != self.opps.keys():
            raise ValueError("Incomplete slot roster")
        self.audit = {k: data[k] for k in ("feature_id", "family_id", "qualifier", "value", "unit",
                                         "scope", "level", "rule_revision", "methodology", "policy")}
        self.audit.update(pin=pin, scenario=choice, assignment=report["assignment"],
                          roster=dependencies.population(event, data["roster_revision"]),
                          withheld_reason=self.withheld, counts=report["counts"],
                          exclusions=report["exclusions"], gaps=report["gaps"],
                          members=report["members"], slots=[self._proof(k) for k in sorted(self.rows)])

    def _proof(self, slot):
        row, opp = self.rows[slot], self.opps[slot]
        info = {k: opp.get(k) for k in ("slot_id", "target_id", "appearance_id", "entity_id", "subject_id",
                                       "entity_kind", "owner_id", "participants", "region", "side", "state_id",
                                       "source", "exclusion", "status", "trait_status", "adequate", "inspected")}
        info["eligibility"] = row["eligibility"]
        if row["revision_id"] is not None:
            info["observation"] = dependencies.observation(self.pin["event_id"], row["revision_id"])
        if not opp["exclusion"] and row["source"] == "adjudication":
            info.update({k: row.get(k) for k in ("alternatives", "missing", "uncertainty", "reason",
                                                "negative_coverage", "evidence", "value")})
            info["review_pins"] = [dependencies.observation(self.pin["event_id"], r)
                                   for r in row["review_pins"]]
        return info

    def scope_key(self, unit):
        return frozenset(scope(self.rows[s]) for s in self.members[unit]["slots"])

    def aligned(self, other, unit):
        target = other.by_scope.get(self.scope_key(unit))
        if target is not None:
            # A state may be named by the matched views even when the target
            # is unqualified. Never combine different witnessed states.
            def states(question, key):
                return {scope(question.rows[s]): question.opps[s]["states"]
                        for s in question.members[key]["slots"] if question.opps[s]["states"]}

            left, right = states(self, unit), states(other, target)
            if any(left[k] != right[k] for k in left.keys() & right.keys()):
                return None
        return target

    def status(self, unit):
        if unit is None:
            return "not_examined"
        status = self.members[unit]["status"]
        if self.withheld and status in RESOLVED:
            return "indeterminate"
        return status


class Evidence:
    def __init__(self, dataset):
        self.data, self.event = dataset, dataset["event_id"]
        text(self.event, *dataset["appearances"])
        self.looks = set(dataset["appearances"])
        if dataset["appearances"] != sorted(self.looks):
            raise ValueError("Use distinct registered appearance IDs in lookup order")
        self.questions = {}
        self.extra = []
        self.limits = ["One event and the declared opportunities only. Independent matching accuracy "
                       "and inventory completeness are unverified."]
        self.cases = {key: set() for key in ("support", "counterexamples", "unresolved")}

    def get(self, alias):
        text(alias)
        if alias not in self.questions:
            if alias not in self.data["questions"]:
                raise ValueError("Unknown measurement alias " + alias)
            q = self.questions[alias] = Question(self.event, self.looks, self.data["questions"][alias])
            if q.withheld:
                self.limits.append(alias + " prevalence withheld. " + q.withheld)
        return self.questions[alias]

    def finish(self, request, summary):
        audit = {name: q.audit for name, q in sorted(self.questions.items())}
        pins = [q["pin"] for q in audit.values()] + self.extra
        pins = list({dump(pin): pin for pin in pins}.values())
        summary.update(evidence=audit, registered_appearances=sorted(self.looks))
        result = dict(module="families", kind=request["kind"], event_id=self.event, method=METHOD,
                      request=request, question_ids=sorted(audit), pins=pins, summary=summary,
                      limitations=self.limits, **{k: sorted(v) for k, v in self.cases.items()})
        result["id"] = "families-" + sha256(dump(result).encode()).hexdigest()
        return snapshot(dict(event_id=self.event, results=[result], limitations=self.limits))
