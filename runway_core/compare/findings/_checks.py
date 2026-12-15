"""Local consistency checks for projections. Currency and full replay belong to compare."""

from collections import Counter
import json


SIDES = ("left", "right")
ROLES = ("support", "counterexamples", "unresolved")
STATUSES = ("present", "absent", "not_applicable", "indeterminate", "conflicting",
            "not_observable", "not_examined")


def dump(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":"))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def label(value):
    check(isinstance(value, str) and value and value.strip() == value and "\0" not in value,
          "Expected a nonempty identifier")
    return value


def ids(values):
    check(isinstance(values, list), "Expected a list of identifiers")
    items = {label(i) for i in values}
    check(len(items) == len(values), "Repeated identifier in list")
    return items


def _notes(values):
    check(isinstance(values, list) and all(isinstance(x, str) for x in values),
          "Expected a list of limitations")


def question(pair, name, side):
    return pair[side]["questions"][pair["matches"][name][side]]


def report(q):
    return q["payload"]["reports"][q["scenario"]]


def populations(pair):
    events = {}
    for side in SIDES:
        data = pair[side]
        event_id = label(data["event_id"])
        event = data["event"]
        check(event_id == event["event_id"], "Event label disagrees with dataset")
        events[side] = dict(event_id=event_id, registered=len(ids(data["appearances"])),
                            verified_total=event.get("verified_total"),
                            sequence_gaps=event.get("sequence_gaps"))
    check(events["left"]["event_id"] != events["right"]["event_id"], "Need two distinct events")
    check(isinstance(pair["matches"], dict) and pair["matches"], "Expected named matches")
    _notes(pair["limitations"])
    questions = {}
    for name, match in sorted(pair["matches"].items()):
        label(name)
        check(match["status"] in ("comparable", "blocked"), "Unknown alignment status")
        _notes(match["reasons"])
        _notes(match["cautions"])
        item = questions[name] = dict(status=match["status"], reason_count=len(match["reasons"]),
                                     caution_count=len(match["cautions"]))
        for side in SIDES:
            q = question(pair, name, side)
            pin, p = q["pin"], q["payload"]
            check(pin["namespace"] == pin["kind"] == "measurement" and
                  pin["event_id"] == events[side]["event_id"] == p["event_id"] and
                  type(pin["revision"]) is int and pin["revision"] > 0, "Wrong measurement pin")
            members = report(q)["members"]
            item[side] = dict(alias=label(match[side]), pin=pin, scenario=label(q["scenario"]),
                              scenarios=sorted(p["reports"]), unit=p["unit"], level=p["level"],
                              basis=p["basis"], feature_id=p["feature_id"],
                              excluded_unit_ids=sorted(m["unit_id"] for m in members
                                                       if m["status"] == "not_applicable"),
                              no_member=sorted(set(pair[side]["appearances"]) -
                                               {m["appearance_id"] for m in members}))
    return events, questions


def rows(results, pair):
    """Canonical order. Collapse literal repeats. Reject conflicting ID reuse."""
    from ...dependencies import ledger

    check(isinstance(results, list), "Expected a list of replayed rows")
    registered = {s: set(pair[s]["appearances"]) for s in SIDES}
    seen, unique, repeats = {}, {}, Counter()
    for row in results:
        check(isinstance(row, dict), "Expected a comparison result object")
        key = label(row["id"])
        signature = dump(row)
        check(json.loads(signature) == row, "Expected finite JSON")
        if key in seen:
            check(seen[key] == signature, "Contradictory results for the same ID")
            repeats[key] += 1
            continue
        seen[key] = signature
        unique[key] = row
        label(row["kind"])
        check(row["module"] in ("measures", "patterns", "sensitivity"),
              "Unknown comparison module")
        check(isinstance(row["summary"], dict) and isinstance(row["request"], dict),
              "Expected a summary and a replay request")
        check(row["status"] in ("descriptive", "exploratory", "withheld"), "Unknown status")
        _notes(row["limitations"])
        names = ids(row["question_ids"])
        check(names and names <= pair["matches"].keys(), "Unknown or missing question")
        if any(pair["matches"][n]["status"] == "blocked" for n in names):
            check(row["status"] == "withheld", "Blocked alignment cannot support comparisons")
        check(isinstance(row["pins"], list) and all(isinstance(pin, dict) for pin in row["pins"]),
              "Expected typed pins")
        for pin in row["pins"]:
            check(pin["event_id"] in (pair["left"]["event_id"], pair["right"]["event_id"]),
                  "Pin outside the named events")
            ledger._validate(pin["event_id"], pin)
        supplied = {dump(pin) for pin in row["pins"]}
        check(all(dump(question(pair, n, s)["pin"]) in supplied for s in SIDES for n in names),
              "Missing measurement pin")
        for role in ROLES:
            check(isinstance(row[role], dict) and set(row[role]) == set(SIDES),
                  "Expected separate case ledgers")
            for side in SIDES:
                check(ids(row[role][side]) <= registered[side], "Appearance outside event")
    return [unique[k] for k in sorted(unique)], dict(repeats)


def validate_counts(counts):
    n, p, a, u = (counts[k] for k in ("eligible", "present", "absent", "unresolved"))
    check(all(type(i) is int and i >= 0 for i in (n, p, a, u)) and p + a + u == n,
          "Positive, negative and unresolved counts must partition the eligible population")
    for key in ("excluded", "not_applicable"):
        check(key not in counts or type(counts[key]) is int and counts[key] >= 0,
              "Invalid exclusion count")
    if "resolved" in counts:
        check(type(counts["resolved"]) is int and counts["resolved"] == p + a,
              "Inconsistent resolution totals")


def _ledger(row, side, counts, members, *, unmatched=()):
    groups = {key: set() for key in ROLES}
    statuses = Counter()
    for m in members:
        status = m["status"]
        check(status in STATUSES, "Unknown member status")
        statuses[status] += 1
        if status != "not_applicable":
            role = {"present": "support", "absent": "counterexamples"}.get(status, "unresolved")
            groups[role].add(m["appearance_id"])
    check(all(statuses[k] == counts[k] for k in ("present", "absent")) and
          len(members) == counts["eligible"] + statuses["not_applicable"] and
          statuses["not_applicable"] == counts.get("excluded", counts.get("not_applicable", 0)),
          "Reported totals disagree with measured units")
    if "statuses" in counts:
        check(dump(dict(statuses)) == dump(counts["statuses"]), "Inconsistent status breakdown")
    else:
        check(all(counts[k] == statuses[k] for k in STATUSES), "Inconsistent status breakdown")
    groups["unresolved"].update(unmatched)
    for role in ROLES:
        check(set(row[role][side]) == groups[role], "Cases disagree with measured units")


def prevalence(row, pair):
    name, = row["question_ids"]
    check(row["request"].get("question", name) == name, "Wrong prevalence label")
    counts = {}
    for side in SIDES:
        r = report(question(pair, name, side))
        c = counts[side] = r["counts"]
        if row["kind"] == "prevalence" or side in row["summary"]:
            check(dump(c) == dump(row["summary"][side]), "Prevalence differs from the selected report")
        validate_counts(c)
        check(r.get("withheld_reason") == c.get("withheld_reason"), "Inconsistent withholding")
        ids([m["unit_id"] for m in r["members"]])
        if c["unit"] == "appearance":
            ids([m["appearance_id"] for m in r["members"]])
        if not r.get("withheld_reason"):
            _ledger(row, side, c, r["members"])
    return counts


def joint(row, pair):
    summary = row["summary"]
    check(len(row["question_ids"]) == 2 and row["question_ids"] == row["request"]["questions"],
          "Expected two joint questions")
    counts = {}
    for side in SIDES:
        c = counts[side] = summary[side]
        if c is None:
            check(row["status"] == "withheld", "No joint count")
            continue
        validate_counts(c)
        inner = summary["within"][side]
        record = inner["summary"]
        check(inner["event_id"] == pair[side]["event_id"] and
              inner["question_ids"] == [pair["matches"][n][side] for n in row["question_ids"]] and
              dump(c) == dump(record["joint"]) and summary["unit"] == record["unit"] and
              summary["timing"] == record["timing"], "Joint count or scope differs from source")
        cases = record["cases"]
        ids([m["key"] for m in cases])
        if summary["unit"] == "appearance":
            ids([m["appearance_id"] for m in cases])
        outside = {m["appearance_id"] for members in record["unmatched"].values()
                   for m in members if m["status"] != "not_applicable"}
        _ledger(row, side, c, cases, unmatched=outside)
    return counts


def designs(row, pair):
    """Check base outcomes separately from appearance pointers for the variants."""
    summary, request = row["summary"], row["request"]
    mode = summary["mode"]
    check(mode in ("any", "all") and request["mode"] == mode and
          row["question_ids"] == [request["trait"]], "Wrong design question")
    counts = {}
    for side in SIDES:
        inner = summary["within"][side]
        group = inner["summary"]["groupings"]["selected"]
        c = counts[side] = summary[side]
        check(inner["event_id"] == pair[side]["event_id"] and
              dump(c) == dump(group.get("prevalence", {}).get(mode)), "Wrong base design counts")
        if c is None:
            check(row["status"] == "withheld", "No supported design count")
            continue
        validate_counts(c)
        outcomes = {k: d[mode] for k, d in group["designs"].items() if mode in d}
        total = Counter(outcomes.values())
        check(c["statuses"] == outcomes and set(total) <= set(STATUSES) and
              all(total[k] == c[k] for k in STATUSES), "Base outcomes disagree with counts")
    return counts


def comparison(row, counts):
    from ..contract import contrast

    expected = contrast(*(counts[s] or {"withheld_reason": "Unavailable"} for s in SIDES))
    if "contrast" in row["summary"] or row["kind"] != "sensitivity":
        proposed = row["summary"]["contrast"]
        check(all(proposed[k] == v and type(proposed[k]) is not bool for k, v in expected.items()),
              "Contrast disagrees with the selected counts")
    check(row["status"] == "withheld" or expected["direction"] != "withheld",
          "No estimate for this denominator")
    return expected
