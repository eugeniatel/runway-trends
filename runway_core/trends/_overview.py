"""An index into a replayed draft. Preserve contrary cases and the comparison frame."""


def _weighting(comparison):
    if comparison is None:
        return None
    change = comparison["matched_weighting"]["change"]
    equal, pooled = change["equal_house"], change["pooled_looks"]
    comparable = "withheld" not in (equal["direction"], pooled["direction"])
    return dict(earlier=comparison["earlier"], later=comparison["later"],
                matched=comparison["matched"], equal_house=equal, pooled_looks=pooled,
                different_directions=equal["direction"] != pooled["direction"] if comparable else None)


def _house(path, finding, peers):
    last = path["periods"][-1]
    selected = last["selected"]
    current = {k: last.get(k) for k in ("year", "event_id", "status", "presence", "bounds_pct",
                                         "alias", "scenario", "unit", "pin")}
    current["selected_counts"] = None if selected is None else {
        k: selected[k] for k in ("eligible", "present", "absent", "unresolved", "not_applicable")}
    return dict(latest=current, finding_status=finding["status"], observed_pattern=path["pattern"],
                rate_path=path["prevalence_path"], peer_assessment=peers.get("assessment"),
                previous_change=path["steps"][-1] if path["steps"] else None,
                first_year_change=path["baseline_changes"][-1] if path["baseline_changes"] else None,
                unavailable_years=[r["year"] for r in path["periods"] if r["presence"] == "withheld"],
                unresolved_years=[r["year"] for r in path["periods"] if r["presence"] == "unresolved"])


def _question(result):
    spread = result["spread"]
    findings = result["findings"]["findings"]
    by_house = {f["house"]: f for f in findings if f["scope"] == "house"}
    breadth, = [f for f in findings if f["scope"] == "panel"]
    last = spread["periods"][-1]
    return dict(houses={h: _house(path, by_house[h], result["distinctiveness"].get(h, {}))
                        for h, path in result["history"]["houses"].items()},
                latest_breadth={k: last[k] for k in ("year", "frame", "present", "absent",
                                                     "unresolved", "unavailable", "newly_observed",
                                                     "returning", "continuing", "lost")},
                breadth_assessment=spread["assessment"], finding_status=breadth["status"],
                previous_weighting=_weighting(spread["transitions"][-1] if spread["transitions"] else None),
                endpoint_weighting=_weighting(spread["endpoints"]),
                flags=sorted({f["code"] for f in result["robustness"]["flags"]}),
                material_flags=sorted({f["code"] for f in result["robustness"]["flags"] if f["material"]}))


def project(packet):
    return dict(status="draft", fingerprint=packet["fingerprint"], search=packet["search"],
                questions={k: _question(r) for k, r in packet["results"].items()},
                limitations=packet["limitations"] + [
                    "Observed patterns describe the specified window. Check finding status and flags "
                    "before interpreting them. Selected counts explain one eligibility choice.",
                    "Changes use percentage points. House breadth counts houses, not looks.",
                    "Follow each question into results in the full draft for the exact cases and alternatives."])
