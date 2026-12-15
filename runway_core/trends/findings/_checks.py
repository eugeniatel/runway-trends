"""Local consistency checks only. The operator replays the complete plan."""

from collections import Counter
import json


STATES = ("present", "absent", "not_examined", "not_observable", "indeterminate",
          "conflicting", "not_applicable")
GROUPS = ("present", "absent", "unresolved", "unavailable")
PATTERNS = ("persistent", "returning", "emerging_candidate", "isolated", "absent",
            "mixed", "unresolved", "insufficient")
ASSESSMENTS = ("broadening_candidate", "narrowing_candidate", "mixed", "unchanged",
               "unresolved", "insufficient")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def name(value):
    check(isinstance(value, str) and value and value.strip() == value and "\0" not in value,
          "Expected a nonempty identifier")
    return value


def number(value):
    check(type(value) is int and value >= 0, "Expected a nonnegative integer")
    return value


def notes(values):
    check(isinstance(values, list) and all(isinstance(v, str) for v in values),
          "Expected a list of notes")
    return len(values)


def _matches(row, expected):
    # Reject e.g. False for a zero change, even though they compare equal in Python.
    return (json.dumps({k: row[k] for k in expected}, sort_keys=True, allow_nan=False)
            == json.dumps(expected, sort_keys=True, allow_nan=False))


def _report(report, unit, registered):
    """Reconstruct every scenario from its measured units, never from slot counts."""
    counts, members = report["counts"], report["members"]
    check(isinstance(counts, dict) and counts.get("unit", unit) == unit
          and isinstance(members, list), "Expected a report in the named unit")
    seen, looks, cases = set(), set(), {s: [] for s in STATES}
    for m in members:
        uid, look, state = name(m["unit_id"]), name(m["appearance_id"]), m["status"]
        check(uid not in seen and state in STATES, "Duplicate unit or invalid D38 status")
        check(unit != "appearance" or uid == look, "Wrong appearance reference")
        seen.add(uid)
        looks.add(look)
        cases[state].append(dict(unit_id=uid, appearance_id=look))
    check(len(looks) <= registered and (unit != "appearance" or len(looks) == len(seen) == registered),
          "Member appearances disagree with registration")
    tally = {s: len(cases[s]) for s in STATES}
    n = len(members) - tally["not_applicable"]
    resolved = tally["present"] + tally["absent"]
    tally.update(eligible=n, resolved=resolved, unresolved=n - resolved)
    for key, value in tally.items():
        if key in counts or key in ("eligible", "present", "absent", "unresolved"):
            check(number(counts[key]) == value, "Counts disagree with the member ledger")
    if "excluded" in counts:
        check(number(counts["excluded"]) == tally["not_applicable"], "Conflicting exclusion count")
    tally["withheld"] = bool(not n or counts.get("withheld_reason") or report.get("withheld_reason"))
    return tally, cases


def _cell(panel, house, year, cell):
    from ..contract import describe

    status, event = cell["status"], cell["event_id"]
    check(cell["house"] == house and number(cell["year"]) == year
          and status in ("usable", "missing", "blocked"), "Misplaced or invalid panel cell")
    row = dict(house=house, year=year, event_id=event, status=status,
               reason_count=notes(cell["reasons"]), caution_count=notes(cell["cautions"]),
               presence="withheld", counts=None, bounds_pct=None)
    if status == "missing":
        check(event is None, "A gap cannot cite an event")
        return row
    check(status == "blocked" or not row["reason_count"], "Usable cell has blocking reasons")
    alias, pin = name(cell["alias"]), cell["pin"]
    check(panel["aliases"][name(event)] == alias, "Mismatched question alias")
    check(pin["event_id"] == event and pin["namespace"] == pin["kind"] == "measurement"
          and number(pin["revision"]) > 0 and set(pin) == {"namespace", "kind", "event_id", "revision"},
          "Expected a typed measurement pin for this event")
    row.update(alias=alias, pin=pin, unit=name(cell["unit"]), scenario=name(cell["scenario"]))
    if status == "usable" or "event" in cell:
        metadata = cell["event"]
        check(metadata["event_id"] == event and metadata["house"] == house
              and number(metadata["year"]) == year
              and all(metadata[k] == panel[k] for k in ("season", "line", "positioning")),
              "Event outside this comparison")
    if status == "blocked" and "registered" not in cell:
        return row
    registered, total = number(cell["registered"]), cell["verified_total"]
    if total is not None:
        number(total)
    check(cell.get("event", {}).get("verified_total", total) == total, "Conflicting verified event totals")
    row.update(registered=registered, verified_total=total,
               missing_looks=None if total is None or total < registered else total - registered)
    if status == "blocked":
        return row
    basis = {r["basis"] for r in cell.get("inputs", []) if "basis" in r}
    if "basis" in cell:
        basis.add(cell["basis"])
    check(basis <= {"visual"}, "Only visual observations can supply event prevalence")
    row.update(basis=next(iter(basis), None), scenarios={})
    for scenario, report in sorted(cell["reports"].items()):
        counts, cases = _report(report, row["unit"], registered)
        row["scenarios"][name(scenario)] = counts
        if scenario == row["scenario"]:
            row.update(counts=counts, cases=cases)
    description = describe(cell)
    row.update(presence=description["presence"], bounds_pct=description["bounds_pct"])
    return row


def _grid(panel):
    houses, years = panel["houses"], panel["years"]
    check(isinstance(houses, list) and houses and len({name(h) for h in houses}) == len(houses)
          and set(panel["cells"]) == set(houses), "Expected the named houses once each")
    check(isinstance(years, list) and years and years == sorted({number(y) for y in years}),
          "Expected ordered, unique target years")
    for k in ("question", "season", "line", "positioning"):
        name(panel[k])
    events, gaps, units = set(), set(), set()
    rows = {}
    for h in houses:
        cells = panel["cells"][h]
        check(set(cells) == {str(y) for y in years}, "Expected a cell for each target year")
        rows[h] = []
        for year in years:
            row = _cell(panel, h, year, cells[str(year)])
            rows[h].append(row)
            if row["status"] == "missing":
                gaps.add((h, year))
                continue
            check(row["event_id"] not in events, "Repeated event")
            events.add(row["event_id"])
            if row["status"] == "usable":
                units.add(row["unit"])
    check(len(units) <= 1, "Incompatible measured units")
    check(events == set(panel["aliases"]), "Off-panel event alias")
    gap_keys = [(name(g["house"]), number(g["year"])) for g in panel["gaps"]]
    check(set(gap_keys) == gaps and len(gap_keys) == len(gaps), "Inconsistent declared gaps")
    return rows


def _periods(rows, years, spread):
    check(spread["assessment"] in ASSESSMENTS, "Unknown panel assessment")
    periods = spread["periods"]
    check(isinstance(periods, list) and [number(p["year"]) for p in periods] == years,
          "Expected spread for exactly the named years in order")
    result = []
    for i, period in enumerate(periods):
        groups = {k: [] for k in GROUPS}
        for h in rows:
            state = rows[h][i]["presence"]
            groups["unavailable" if state == "withheld" else state].append(h)
        for key, expected in groups.items():
            check(isinstance(period[key], list) and Counter(period[key]) == Counter(expected),
                  "Spread disagrees with the measured house cases")
        counts = {k: len(v) for k, v in groups.items()}
        bounds = [counts["present"], len(rows) - counts["absent"]]
        if "frame" in period:
            frame = period["frame"]
            check(number(frame["n"]) == len(rows) and all(number(frame[k]) == counts[k] for k in counts)
                  and [number(v) for v in frame["bounds"]] == bounds, "Conflicting panel totals")
        result.append(dict(year=years[i], houses=len(rows), bounds=bounds,
                           events={h: rows[h][i]["event_id"] for h in rows}, **groups))
    if not any(p["unavailable"] or p["unresolved"] for p in result):
        membership = [set(p["present"]) for p in result]
        gains = [b - a for a, b in zip(membership, membership[1:])]
        losses = [a - b for a, b in zip(membership, membership[1:])]
        # Check the supplied reading against its witnesses, including follow-up.
        supported = {
            "unchanged": not any(gains + losses),
            "mixed": any(gains) and any(losses),
            "broadening_candidate": not any(losses) and len(set().union(*gains[:-1])) > 1,
            "narrowing_candidate": not any(gains) and len(set().union(*losses[:-1])) > 1,
        }
        check(supported.get(spread["assessment"], True), "Panel assessment contradicts the house cases")
    return result


def _flags(flags, rows):
    check(isinstance(flags, list), "Expected a list of robustness flags")
    refs = []
    for i, flag in enumerate(flags):
        h = flag["house"]
        check((h is None or h in rows) and type(flag["material"]) is bool,
              "Invalid robustness flag or house")
        code = name(flag["code"])
        name(flag["reason"])
        ref = dict(index=i, house=h, material=flag["material"],
                   code=code if code.replace("_", "").isalnum() else "other")
        targets = rows[h] if h is not None else [row for group in rows.values() for row in group]
        if flag.get("earlier_year") is not None:
            ref["earlier_year"] = number(flag["earlier_year"])
            check(any(r["year"] == ref["earlier_year"] for r in targets), "Unknown earlier year")
        if flag.get("year") is not None:
            ref["year"] = number(flag["year"])
            targets = [r for r in targets if r["year"] == ref["year"]]
            check("earlier_year" not in ref or ref["earlier_year"] < ref["year"],
                  "Invalid robustness comparison years")
        if flag.get("event_id") is not None:
            ref["event_id"] = name(flag["event_id"])
            targets = [r for r in targets if r["event_id"] == ref["event_id"]]
        if "omitted_house" in flag:
            check(flag["omitted_house"] in rows, "Unknown omitted house")
            ref["omitted_house"] = flag["omitted_house"]
        if "scenario" in flag:
            ref["scenario"] = name(flag["scenario"])
            targets = [r for r in targets if ref["scenario"] in r.get("scenarios", {})]
        check(targets, "Robustness flag outside the target")
        refs.append(ref)
    return refs


def _history(panel, house, rows, record):
    from ..contract import contrast, describe

    years, cells = panel["years"], panel["cells"][house]
    pattern = record["pattern"]
    check(pattern in PATTERNS and isinstance(record["years"], list)
          and [number(y) for y in record["years"]] == years,
          "Unknown house pattern or years outside the target")
    notes(record["limitations"])
    path = [r["presence"] for r in rows]
    check(record.get("presence_path", path) == path, "Inconsistent presence history")
    if "periods" in record:
        periods = record["periods"]
        check(isinstance(periods, list) and len(periods) == len(rows), "Incomplete history periods")
        for row, p in zip(rows, periods):
            expected = dict(year=row["year"], event_id=row["event_id"],
                            **describe(cells[str(row["year"])]))
            for key in ("scenario", "alias", "unit", "pin", "registered", "verified_total"):
                if key in p:
                    expected[key] = row[key]
            check(_matches(p, expected), "History disagrees with the measured season")
    steps = [dict(earlier=a, later=b, **contrast(cells[str(a)], cells[str(b)]))
             for a, b in zip(years, years[1:]) if b == a + 1]
    if "steps" in record:
        check(isinstance(record["steps"], list) and len(record["steps"]) == len(steps) and all(
            _matches(s, expected) for s, expected in zip(record["steps"], steps)),
            "History disagrees with prevalence changes")
    if set(path) <= {"present", "absent"}:
        present = [i for i, p in enumerate(path) if p == "present"]
        supported = {
            "persistent": len(present) == len(path),
            "absent": not present,
            "isolated": len(present) == 1,
            "returning": path[-1] == "present" and any(
                b > a + 1 for a, b in zip(present, present[1:])),
            "emerging_candidate": len(present) > 1 and path[0] == "absent"
                                  and present == list(range(present[0], len(path))),
            "mixed": len(set(path)) > 1,
        }
        check(supported.get(pattern, True), "House pattern contradicts measured presence")
    return steps


def sources(panel, history, spread, robustness):
    rows = _grid(panel)
    for output in (panel, history, spread, robustness):
        notes(output["limitations"])
        check(all(output.get(k, panel[k]) == panel[k]
                  for k in ("question", "season", "line", "positioning", "years")),
              "Results for a different question or scope")
        houses = output.get("houses", rows)
        check(isinstance(houses, (list, dict)) and len(houses) == len(rows) and set(houses) == set(rows),
              "Results for a different house panel")
    steps = {h: _history(panel, h, rows[h], history["houses"][h]) for h in rows}
    return rows, steps, _periods(rows, panel["years"], spread), _flags(robustness["flags"], rows)
