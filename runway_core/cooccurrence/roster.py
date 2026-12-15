"""Align frozen D44 members across rosters, keeping every slot for inspection."""

from collections import defaultdict
import json


class EligibilityConflict(ValueError):
    """Two individually valid scenarios cannot hold for the same opportunity."""


def key(parts):
    return json.dumps(parts, sort_keys=True, separators=(",", ":"), allow_nan=False)


def label(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("Expected a nonempty, trimmed identifier")
    return value


def indexed(rows, field):
    result = {}
    for row in rows:
        name = label(row[field])
        if name in result:
            raise ValueError("Duplicate " + field)
        result[name] = row
    return result


OWNERS = {"physical_item", "visible_form", "component", "layer", "region"}
PAIRS = {"pair", "interface"}
SYMMETRIC = {"attachment", "styling_color_match", "styling_contrast", "styling_contact",
             "styling_asymmetry", "surfaces_family_echo", "surfaces_contrast",
             "beauty_echo", "beauty_contrast", "beauty_contact", "styling_strata",
             "surfaces_continuation", "beauty_continuity"}


def wearer(slot):
    if slot.get("entity_kind") == "subject":
        return label(slot["entity_id"])
    if slot.get("entity_kind") == "appearance" or slot["entity_id"] is None:
        return None
    return label(slot["subject_id"])


class Question:
    """One chosen, current measurement. A slot ID has meaning only within this question."""

    def __init__(self, q, event, appearances):
        from ..dependencies import _revision, observation
        from ..measurement.counts import _members, _opportunity
        from ..measurement.units import validate_units
        from ..observations.definitions import EDITION
        from ..observations.storage import token

        self.pin = q["pin"]
        rev = _revision(self.pin, event, "measurement", "measurement")
        p = self.payload = q["payload"]
        if (q["current"] is not True or q.get("invalid") or q.get("superseded_by") is not None
                or q["event_id"] != event or q["revision"] != rev or q["kind"] != "measurement"
                or p["event_id"] != event or p["stage"] != "adjudication"
                or p["methodology"] != EDITION):
            raise ValueError("Expected a current adjudicated measurement of this event")
        if p["basis"] != "visual":
            raise ValueError("Visual co-occurrence cannot use attributed source claims")
        self.scenario = label(q["scenario"])
        r = p["reports"][self.scenario]
        self.assignment = r["assignment"]
        self.policy = policy = p["policy"]
        self.grain = policy["opportunity"]
        self.unit = p["unit"]
        self.withheld = r["withheld_reason"] or r["counts"].get("withheld_reason") or policy["withheld_reason"]
        self.members = indexed(r["members"], "unit_id")
        inputs = indexed(p["inputs"], "slot_id")
        opportunities = indexed(r["opportunities"], "slot_id")
        if inputs.keys() != opportunities.keys():
            raise ValueError("Match every frozen slot to one opportunity and input")
        disputed = {s["target_id"] for s in inputs.values() if s["eligibility"] == "unknown"}
        if (disputed != self.assignment.keys() or any(type(v) is not bool for v in self.assignment.values())
                or (not disputed and self.scenario != "fixed")):
            raise ValueError("Expected a complete eligibility scenario")
        validate_units(p, p["inputs"])
        # Check the stored units against Phase 5 itself. Never infer a
        # member answer from a label, description count or favorable slot.
        if _members(p, [opportunities[s] for s in inputs]) != r["members"]:
            raise ValueError("Member disagrees with the frozen counting policy")
        represented = {m["appearance_id"] for m in self.members.values()}
        if not represented <= appearances or (self.unit == "appearance" and represented != appearances):
            raise ValueError("Inconsistent registered appearance population")
        self.slots = {}
        for sid, row in inputs.items():
            op = opportunities[sid]
            if (row["stage"] != "adjudication"
                    or any(row[k] != p[k] for k in ("feature_id", "basis", "qualifier", "family_id"))
                    or op != _opportunity(p, row, self.assignment)):
                raise ValueError("Opportunity outside its frozen question or scope")
            trace = {k: row[k] for k in ("bag_id", "eligibility", "assessments", "issue") if k in row}
            for field, target in (("revision_id", "observation_pin"),
                                  ("independence_revision", "independence_pin")):
                if row.get(field) is not None:
                    token(row[field])
                    trace[target] = observation(event, row[field])
            if row["source"] == "adjudication":
                if (row.get("origin") != "human" or row.get("rule_revision") != p["rule_revision"]
                        or not row["revision_id"] or not row["review_pins"]
                        or set(row["review_pins"]) != set(row["current_review_pins"])
                        or row["recorded_status"] != row["status"]
                        or (row["status"] == "absent" and not row.get("negative_coverage"))
                        or (row["status"] in ("present", "absent") and not any(
                            e["role"] == "support" and e["visibility"] == "clear" for e in row["evidence"]))):
                    raise ValueError("Unsupported classification in a measurement")
                trace.update({k: row[k] for k in ("origin", "evidence", "reason", "method")})
                trace["reviews"] = [observation(event, pin) for pin in row["review_pins"]]
            else:
                if row["status"] != "not_examined":
                    raise ValueError("Unsupported answer outside adjudication")
                # A stale or machine head can still have a recorded value.
                # Preserve its historical pin and the reason for the gap only.
                op = {k: v for k, v in op.items() if k not in (
                    "value", "states", "negative_coverage", "alternatives", "missing", "uncertainty")}
            if len(op.get("participants", ())) == 2:
                if op["predicate"] in SYMMETRIC:
                    trace["symmetric"] = True
                else:
                    source, target = op["participants"]
                    trace["roles"] = dict(source=source, target=target)
            self.slots[sid] = dict(op, **trace)
        self.descriptor = dict(
            {k: p[k] for k in ("feature_id", "question", "scope", "unit", "level", "methodology",
                               "rule_revision", "roster_revision", "policy", "qualifier", "family_id",
                               "value", "basis")},
            pin=self.pin, scenario=self.scenario, assignment=self.assignment,
            no_member=sorted(appearances - represented),
            alternatives=sorted(p["reports"]), method=q["method"], source_versions=q["source_versions"],
            exclusions=r["exclusions"], gaps=r["gaps"], withheld_reason=self.withheld)

    def supporting(self, member):
        from ..measurement.counts import _direct

        # One bag can have conflicting local reports while a second bag
        # establishes presence in this look. Only the latter can witness a
        # same-view match. Form slots can be independent even in one look.
        groups = defaultdict(list)
        for sid in member["slots"]:
            slot = self.slots[sid]
            if not slot["exclusion"]:
                local = slot["opportunity_key"] if self.payload["feature_id"] != "form_presence" else sid
                groups[local or sid].append(slot)
        return [s for g in groups.values() if _direct(g, "trait_status") == "present"
                for s in g if s["trait_status"] == "present"]

    def identity(self, member, unit):
        """The predicate and operator's target label are not cross-question join keys."""
        look = member["appearance_id"]
        if unit == "appearance":
            return key([look])
        first = self.slots[member["slots"][0]]
        if self.grain in PAIRS and first.get("participants"):
            return key([look, first["state_id"], sorted(first["participants"]),
                        first["region"], first["side"]])
        return label(member["semantic_key"])

    def participant(self, member):
        if self.unit in OWNERS:
            return label(member["owner_id"])
        ids = {self.slots[s].get("bag_id") or self.slots[s]["entity_id"] for s in member["slots"]}
        if (self.policy["rollup"] != "direct" or len(ids) != 1 or self.grain in PAIRS
                or self.grain in ("group", "assembly")
                or any(self.slots[s].get("entity_kind") in ("appearance", "relationship")
                       for s in member["slots"])):
            raise ValueError("Specify one localized participant per member")
        return label(ids.pop())


def compatible(left, right, unit):
    p, q = left.payload, right.payload
    if left.pin == right.pin or all(p[k] == q[k] for k in (
            "feature_id", "qualifier", "value", "family_id", "basis")):
        raise ValueError("Co-occurrence needs two distinct propositions")
    if p["methodology"] != q["methodology"]:
        raise ValueError("Incompatible methodology editions")
    for tid in left.assignment.keys() & right.assignment.keys():
        if left.assignment[tid] != right.assignment[tid]:
            raise EligibilityConflict("Contradictory assignments for a shared target")
    # Scenario names are local to each report. Test shared assignments
    # even when they have different target IDs within appearance rollups.
    subjects, assignments = {}, {}
    for question in (left, right):
        for slot in question.slots.values():
            if slot["entity_id"] and slot["target_id"] in question.assignment:
                anchor = (slot["appearance_id"], slot["entity_id"], slot["region"],
                          slot["state_id"], slot["side"])
                included = question.assignment[slot["target_id"]]
                if assignments.setdefault(anchor, included) != included:
                    raise EligibilityConflict("Contradictory scenarios for one disputed opportunity")
            person = wearer(slot)
            if person and subjects.setdefault(slot["appearance_id"], person) != person:
                raise ValueError("Cannot combine different wearers within one appearance")
    if unit == "participant_pair":
        if "appearance" in (left.unit, right.unit):
            raise ValueError("Specify localized participant measures")
        return
    if left.unit != unit or right.unit != unit:
        raise ValueError("Use the same frozen counting unit on both questions")
    if unit in ("target", "side", "pair") and left.grain != right.grain:
        raise ValueError("Align comparable opportunities at the same grain")


def _index(question, unit):
    by_key = {}
    for member in question.members.values():
        identity = question.identity(member, unit)
        if identity in by_key:
            raise ValueError("Repeated member or inverse pair")
        by_key[identity] = member
    return by_key


def _selected_pairs(left, right, request):
    seen = set()
    for pair in request["pairs"]:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Expected [left unit_id, right unit_id] for every declared pair")
        a, b = left.members[label(pair[0])], right.members[label(pair[1])]
        if a["appearance_id"] != b["appearance_id"]:
            raise ValueError("A participant pair requires the same appearance and wearer")
        source, target = left.participant(a), right.participant(b)
        if source == target:
            raise ValueError("A participant cannot be paired with itself")
        if a["state_ids"] and b["state_ids"] and set(a["state_ids"]).isdisjoint(b["state_ids"]):
            raise ValueError("Declared participants have incompatible states")
        # Repeated members may have different partners. Reversing the
        # same endpoints at the same scopes never adds another comparison.
        endpoints = []
        for q, m, participant in ((left, a, source), (right, b, target)):
            contexts = {key([q.slots[s][k] for k in ("region", "side", "state_id")])
                        for s in m["slots"]}
            endpoints.append([participant, sorted(contexts)])
        identity = key([a["appearance_id"], sorted(endpoints)])
        if identity in seen:
            raise ValueError("Repeated or inverse participant pair")
        seen.add(identity)
        yield identity, a, b, [source, target]


def align(left, right, request):
    unit = request["unit"]
    if unit == "participant_pair":
        yield from _selected_pairs(left, right, request)
        return
    a, b = _index(left, unit), _index(right, unit)
    for identity in sorted(a.keys() & b.keys()):
        m, n = a[identity], b[identity]
        if m["appearance_id"] != n["appearance_id"]:
            raise ValueError("Cross-appearance match")
        if left.assignment and right.assignment:
            # Target IDs can differ across questions about one disputed unit.
            votes = [{q.assignment[q.slots[s]["target_id"]] for s in member["slots"]
                      if q.slots[s]["target_id"] in q.assignment}
                     for q, member in ((left, m), (right, n))]
            if unit != "appearance" and all(votes) and votes[0] != votes[1]:
                raise EligibilityConflict("Contradictory scenarios for one disputed unit")
        participants = []
        if left.grain in PAIRS and unit != "appearance":
            x, y = left.slots[m["slots"][0]], right.slots[n["slots"][0]]
            participants = x["participants"]
            if x["predicate"] in SYMMETRIC:
                participants = y["participants"]
                if y["predicate"] in SYMMETRIC:
                    participants = sorted(participants)
            elif y["predicate"] not in SYMMETRIC and participants != y["participants"]:
                raise ValueError("Align source and target roles in directed pairs")
        yield identity, m, n, participants
