"""Check a detached collection.build snapshot without opening its database."""

from hashlib import sha256
import json


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _detail(item, event, kind):
    from ...dependencies import _revision, observation
    from ...measurement.storage import _reading_ids
    from ...observations.storage import dump, text, token

    revision = _revision(item["pin"], event, "measurement", kind)
    token(item["revision"])
    text(item["method"], item["name"])
    require(item["revision"] == revision and item["event_id"] == event and item["kind"] == kind
            and item["current"] is True and item["invalid"] == [] and item["superseded_by"] is None,
            f"Expected a current {kind} for this event")
    data = item["payload"]
    ids = _reading_ids(kind, data)
    for key in ids:
        token(key)
    require(dump(item["observation_pins"]) == dump([observation(event, key) for key in ids]),
            "Observation pins disagree with the measurement ledger")
    require(isinstance(item["source_versions"], dict), "Missing source version record")
    return data


def _population(dataset, roster):
    from ...measurement.roster import _slots
    from ...observations.storage import dump, text

    pop = roster["population"]
    looks = dataset["appearances"]
    require(dump(pop["event"]) == dump(dataset["event"]) and
            [row["appearance_id"] for row in pop["appearances"]] == looks,
            "Roster population differs from the collection")
    ids = set(looks)
    for group in ("appearances", "states", "targets"):
        for row in pop[group]:
            require(row["event_id"] == dataset["event_id"] and row["appearance_id"] in ids,
                    "Out-of-scope population row")
    for row in pop["targets"]:
        require(row["feature"] == roster["feature_id"]
                and row["eligibility"] in ("eligible", "excluded", "unknown"),
                "Wrong target feature or eligibility")
    slots = roster["slots"]
    states = {(s["appearance_id"], s["state_id"]) for s in pop["states"]}
    expected = _slots(pop, roster["feature_id"], roster["unit"])
    require(len({s["slot_id"] for s in slots}) == len(slots) == len(expected),
            "Incomplete roster or duplicate opportunity")
    for slot, base in zip(slots, expected):
        text(slot["slot_id"])
        require(all(slot[k] == v for k, v in base.items()), "Changed opportunity or eligibility")
        if slot["state_id"] is not None:
            require((slot["appearance_id"], slot["state_id"]) in states,
                    "Unknown state in this appearance")


def _question(dataset, alias):
    from ...composition._frame import _check_input
    from ...dependencies import _revision
    from ...measurement.counts import _report
    from ...measurement.units import REQUIRE_QUALIFIER, counting_policy
    from ...observations.registry import LIST_FIELDS, TEXT_FIELDS
    from ...observations.storage import dump, text, token

    event = dataset["event_id"]
    q, r = dataset["questions"][alias], dataset["rosters"][alias]
    p, frame = _detail(q, event, "measurement"), _detail(r, event, "roster")
    text(alias, q["scenario"], p["feature_id"], p["scope"], p["level"], p["question"], p["methodology"])
    token(q["parent"])
    token(p["roster_revision"])
    require(_revision(q["parent_pin"], event, "measurement", "roster") == q["parent"]
            == r["revision"] == p["roster_revision"] < q["revision"]
            and r["parent"] is None and r["parent_pin"] is None
            and p["event_id"] == event and p["stage"] == "adjudication",
            "Expected an adjudicated measurement with its own roster")
    for key in ("feature_id", "rule_revision", "methodology", "question", "scope", "level",
                "unit", "target_unit", "basis", "family_id", "qualifier", "value", "policy"):
        require(dump(p[key]) == dump(frame[key]), f"Measurement disagrees with roster on {key}")
    rule = dataset["rules"][p["feature_id"]]
    definition = rule["definition"]
    token(rule["rule_revision"])
    token(p["rule_revision"])
    if p["qualifier"] != "" or p["feature_id"] in REQUIRE_QUALIFIER:
        text(p["qualifier"])
    require(set(definition) == LIST_FIELDS | TEXT_FIELDS
            and rule["feature_id"] == p["feature_id"] and rule["rule_revision"] == p["rule_revision"]
            and rule["methodology"] == p["methodology"] and p["basis"] in definition["bases"]
            and definition["unit"] == p["target_unit"], "Inconsistent recording definition")
    policy = counting_policy(rule, p["unit"], value=p["value"], qualifier=p["qualifier"])
    require(dump(policy) == dump(p["policy"]) and policy["value"] == p["value"],
            "Counting policy differs from the recording rule")
    _population(dataset, frame)
    require([s["slot_id"] for s in frame["slots"]] == [row["slot_id"] for row in p["inputs"]],
            "Expected the entire frozen roster including unexamined slots")
    for row in p["inputs"]:
        _check_input(p, row)
        if row["source"] == "adjudication":
            token(row["rule_revision"])
            require(row["methodology"] == p["methodology"], "Inconsistent reading methodology")
        for assessment in row["assessments"]:
            require(assessment["target_id"] == row["target_id"]
                    and assessment["source_id"] in q["source_versions"], "Wrong assessment target or source")
    # Reuse Phase 5 grouping, exclusion, withholding and missingness rules.
    # Canonical JSON also distinguishes a boolean from an integer count.
    report = p["reports"][q["scenario"]]
    require(dump(_report(frame, p["inputs"], report["assignment"])) == dump(report),
            "Selected member ledger or counts disagree with the frozen inputs")
    return report["assignment"]


def _extensions(data):
    from ...dependencies import _revision

    if "orders" in data:
        from ...sequence.orders import context_of, digest
        context = context_of(data)
        expected = {name: digest({k: q[k] for k in ("pin", "payload", "scenario")})
                    for name, q in data["questions"].items()}
        require(context["event"] == data["event"] and data["orders"]["questions"] == expected,
                "Order evidence belongs to a different collection or selection")
    for link in data.get("transitions", []):
        _revision(link["pin"], data["event_id"], "observation", "transformation")


def snapshot(original):
    """Preserve optional extensions outside the Phase 6 base fingerprint."""
    from ...observations.storage import dump, text

    try:
        data = json.loads(dump(original))
        require(isinstance(data, dict) and data == original, "Expected a JSON collection dataset")
        base = {k: v for k, v in data.items() if k not in ("fingerprint", "orders", "transitions")}
        require(sha256(dump(base).encode()).hexdigest() == data["fingerprint"],
                "Collection fingerprint mismatch")
        text(data["event_id"], data["method"], *data["appearances"])
        event = data["event"]
        for k in ("scope", "line", "season", "year", "positioning", "format", "exclusions",
                  "limitations", "expected", "verified_total", "sequence_gaps"):
            require(k in event, f"Missing event field {k}")
        require(data["event_id"] == data["event"]["event_id"]
                and data["appearances"] == sorted(set(data["appearances"])),
                "Inconsistent event or appearance IDs")
        questions = data["questions"]
        require(questions and questions.keys() == data["rosters"].keys()
                and {q["payload"]["feature_id"] for q in questions.values()} == data["rules"].keys(),
                "Expected questions with corresponding rosters and rules")
        assignments = {}
        for alias in questions:
            for target, included in _question(data, alias).items():
                require(assignments.setdefault(target, included) is included,
                        "Conflicting eligibility assignments")
        require(dump(assignments) == dump(data["assignments"]), "Inconsistent selected scenarios")
        _extensions(data)
        return data
    except (KeyError, TypeError, AttributeError, IndexError, RecursionError) as exc:
        raise ValueError("Malformed Phase 6 collection dataset") from exc
