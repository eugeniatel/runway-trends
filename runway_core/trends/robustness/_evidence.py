"""Coverage and recorded conditions. Keep registry context apart from use."""

from collections import Counter

from ...observations.storage import dump


# IDs, dates, locators and local revisions are expected to vary by event.
_SOURCE = ("medium", "category", "publisher", "credit", "provenance", "quality",
           "resolution", "version", "availability", "scope", "completeness",
           "access", "historical_coverage", "limitations")
_EVENT = ("scope", "exclusions", "format", "creative_direction", "limitations")
_COUNTS = ("coverage", "evidence_coverage", "inspection_completion")
_MEASUREMENT = ("basis", "method", "origin", "methodology")
_UNKNOWN = "unrecorded"


def _conditions(inputs, report, sources):
    """Count assessment and reading records, not independent views or units."""
    slots = {s["slot_id"] for s in report["opportunities"] if not s["exclusion"]}
    rows = [i for i in inputs if not report["opportunities"] or i["slot_id"] in slots]
    usage = {}
    for key in ("assessments", "evidence"):
        entries = [e for row in rows for e in row.get(key, [])]
        by_source = Counter(e.get("source_id") for e in entries)
        usage[key] = dict(
            records=len(entries),
            visibility=dict(Counter(e.get("visibility") or _UNKNOWN for e in entries)),
            source_profiles=sorted([dict(metadata=sources.get(name), records=n)
                                    for name, n in by_source.items()], key=dump))
        if key == "assessments":
            for field in ("adequate", "measurable"):
                usage[key][field] = dict(Counter(
                    _UNKNOWN if e.get(field) is None else "yes" if e[field] else "no"
                    for e in entries))
    usage["measurement"] = {
        key: sorted({row[key] for row in rows if row.get(key)}) for key in _MEASUREMENT}
    return usage


def detail(show):
    cell = show.cell
    record = {k: cell[k] for k in ("year", "event_id", "status", "reasons", "cautions")}
    record.update(presence=show.description["presence"], bounds_pct=show.description["bounds_pct"])
    if cell["status"] == "blocked":
        record.update({k: cell[k] for k in ("registered", "verified_total", "pin") if k in cell})
    if cell["status"] != "usable":
        return record
    event = cell["event"]
    sources = {s["source_id"]: {k: s.get(k) for k in _SOURCE} for s in cell["sources"]}
    record.update(scenario=cell["scenario"], pin=cell["pin"], unit=cell["unit"],
                  registered=cell["registered"], verified_total=cell["verified_total"],
                  event={k: event.get(k) for k in (*_EVENT, "sequence_gaps", "expected")},
                  source_profiles=sorted(sources.values(), key=dump), scenarios={})
    for name, report in sorted(cell["reports"].items()):
        data = {k: report[k] for k in ("assignment", "counts", "gaps", "exclusions", "withheld_reason")}
        data["represented_appearances"] = len({m["appearance_id"] for m in report["members"]})
        if report["counts"].get("adequate") is not None:
            data["resolved_without_adequacy"] = [
                m["unit_id"] for m in report["members"]
                if m["status"] in ("present", "absent") and not (m["adequate"] and m["inspected"])]
        data["conditions"] = _conditions(cell["inputs"], report, sources)
        record["scenarios"][name] = data
    return record


def _coverage(record, flag):
    year = record["year"]
    size, total = record.get("registered"), record.get("verified_total")
    if size is not None and (total is None or total != size):
        flag("incomplete_coverage",
             "The registered appearances cannot establish an event census.",
             year=year, registered=size, verified_total=total)
    if record["status"] != "usable":
        flag(record["status"] + "_season",
             " ".join(["The named season cannot supply a comparison.", *record["reasons"]]).strip(),
             year=year)
        return
    event = record["event"]
    if event["sequence_gaps"] or event["expected"] not in (None, size):
        flag("event_coverage", "Check recorded order gaps or the expected count separately.",
             year=year, material=False)
    if not record["source_profiles"] or any(not s["version"] for s in record["source_profiles"]):
        flag("source_coverage", "Source or version metadata is incomplete.",
             year=year, material=False)
    if record["presence"] == "withheld":
        flag("withheld_scenario", "At least one scenario is empty or withheld.", year=year)
    elif record["presence"] == "unresolved":
        flag("unresolved_presence", "The evidence and eligibility choices leave presence open.",
             year=year)
    for name, data in record["scenarios"].items():
        c = data["counts"]
        context = dict(year=year, scenario=name, material=False)
        if data["represented_appearances"] < size:
            flag("roster_coverage", "Some registered appearances have no measured unit. "
                 "Check the declared opportunities.", **context)
        if c["unresolved"]:
            flag("classification_gap", "Some eligible units lack a resolved reading.",
                 unresolved=c["unresolved"], not_examined=c["not_examined"], **context)
        if data.get("resolved_without_adequacy"):
            flag("assessment_gap", "Resolved units lack documented inspection or adequate evidence. "
                 "Their comparability requires review.", year=year, scenario=name,
                 units=data["resolved_without_adequacy"])
        elif any(c.get(k) is not None and c[k] < c["eligible"] for k in ("assessed", "adequate")):
            flag("assessment_gap", "Visual assessment or adequacy is incomplete.", **context)


def _shares(counter):
    n = sum(counter.values())
    return {key: count / n for key, count in counter.items()}


def _profile(record):
    """Use proportions for evidence mix so a larger roster alone is no change."""
    selected = record["scenarios"][record["scenario"]]
    c, conditions = selected["counts"], selected["conditions"]
    profile = {k: c.get(k) for k in _COUNTS}
    profile["assessed_share"] = (c["assessed"] / c["eligible"]
                                 if c.get("assessed") is not None and c["eligible"] else None)
    profile["measurement"] = conditions["measurement"]
    profile["source_profiles"] = record["source_profiles"]
    measured = c["eligible"] + c["not_applicable"]
    profile["eligible_share"] = c["eligible"] / measured if measured else None
    profile["exclusion_reasons"] = sorted(selected["exclusions"])
    for field in ("adequate", "measurable"):
        profile[field] = _shares(conditions["assessments"][field])
    for key in ("assessments", "evidence"):
        usage = conditions[key]
        mix = Counter()
        for entry in usage["source_profiles"]:
            mix[dump(entry["metadata"])] += entry["records"]
        profile[key + "_sources"] = _shares(mix)
        profile[key + "_visibility"] = _shares(usage["visibility"])
        profile[key + "_per_unit"] = usage["records"] / c["eligible"] if c["eligible"] else None
    return profile


def _compare(a, b, flag):
    years = dict(earlier_year=a["year"], year=b["year"])
    before, after = _profile(a), _profile(b)
    for code, fields, reason in (
        ("registry_change", ("source_profiles",),
         "Registered source profiles differ. The list alone does not show which evidence was used."),
        ("source_change", ("assessments_sources", "evidence_sources"),
         "The mix or metadata of sources used in assessments or readings differs."),
        ("visibility_change", ("assessments_visibility", "evidence_visibility"),
         "Recorded visibility differs between the selected populations."),
        ("assessment_change", (*_COUNTS, "assessed_share", "adequate", "measurable",
                               "assessments_per_unit", "evidence_per_unit"),
         "Resolution, assessment coverage or evidence records per eligible unit differ."),
        ("eligibility_change", ("eligible_share", "exclusion_reasons"),
         "The share of eligible units or the reasons for excluding opportunities differ."),
        ("measurement_change", ("measurement",),
         "Recorded observation methods, evidence bases or origins differ."),
    ):
        changed = [k for k in fields if before[k] != after[k]]
        if changed:
            flag(code, reason, fields=changed, material=False, **years)
    for key in _EVENT:
        if a["event"][key] != b["event"][key]:
            selection = key in ("scope", "exclusions")
            flag("selection_change" if selection else key + "_change",
                 "Registered event " + key.replace("_", " ") + " differs. Check comparability.",
                 fields=[key], material=selection, **years)


def inspect(records, flag):
    prior = None
    for record in records:
        _coverage(record, flag)
        if record["status"] == "usable":
            if prior:
                _compare(prior, record, flag)
            prior = record
