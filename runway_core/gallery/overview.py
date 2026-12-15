"""Reconcile position lists across analyses before reporting any totals."""

from collections import Counter

from .common import joint, locations, state
from .inputs import CODES


def _coverage(rows, features):
    def counts(disputed):
        totals = Counter(state(row, f, disputed=disputed) for row in rows for f in features)
        return {code: totals[code] for code in CODES}

    coverage = dict(positions=len(rows), observations=len(features) * len(rows),
                    states=counts(disputed=True),
                    contested=sum(len(row["conflicts"]) for row in rows),
                    with_regions=sum(any(state(r, f) == "1" and locations(r, f)
                                         for f in r["regions"]) for r in rows))
    if coverage["contested"]:
        # Keep original totals for audit without changing undisputed drafts.
        coverage["raw_states"] = counts(disputed=False)
    return coverage


def _counts(codes):
    counts = Counter(codes)
    n = sum(counts.values())
    return dict(n=n, supported=counts["1"], unresolved=counts["?"],
                bounds=[counts["1"], n - counts["0"]])


def _omit_third(codes):
    """Omit every possible contiguous block of the nearest third in turn."""
    if len(codes) < 2:
        return None
    width = (len(codes) + 1) // 3
    remaining = Counter(codes[width:])
    low, high = remaining["1"], remaining["1"] + remaining["?"]
    first_low = first_high = 1
    for i in range(width, len(codes)):
        remaining[codes[i - width]] += 1
        remaining[codes[i]] -= 1
        if remaining["1"] < low:
            low, first_low = remaining["1"], i - width + 2
        if remaining["1"] + remaining["?"] > high:
            high, first_high = remaining["1"] + remaining["?"], i - width + 2
    return dict(n=len(codes) - width, width=width, bounds=[low, high],
                first_omitted_start=[first_low, first_high])


def _check(name, key, observed, expected):
    if observed != expected:
        raise ValueError(f"Inconsistent positions in {name} for {key}")


def _gallery(gallery, index, features, plan, results):
    name, rows = gallery["id"], gallery["rows"]

    def part(module):
        section = results[module]["galleries"][index]
        _check(module, name, section["id"], name)
        return section

    families = part("families")["evidence"]
    pairs = part("relationships")["pairs"]
    series = part("structure")["series"]
    evaluation = part("evaluation")
    questions = results["reliability"]["questions"]
    findings = results["discovery"]["findings"]
    planned = [[f] for f in features] + plan["pairs"]
    predictions = evaluation["features"] + evaluation["hypotheses"]
    _check("evaluation", name, [p["features"] for p in predictions], planned)
    _check("relationships", name, [[p["first"], p["second"]] for p in pairs], plan["pairs"])

    summaries = []
    for i, query in enumerate(planned):
        key = "+".join(query)
        codes = [joint(r, query) for r in rows]
        positions = {"1": [], "0": [], "?": []}
        for row, code in zip(rows, codes):
            positions[code].append(row["number"])
        expected = [positions["1"], positions["0"], positions["?"]]
        trace = questions[key]["trace"][name]
        _check("evaluation", key, predictions[i]["positions"], positions)
        _check("reliability", key, [trace["present"], trace["absent"], trace["unresolved"]], expected)
        _check("structure", key, [series[key]["supported_positions"], series[key]["unresolved_positions"]],
               [positions["1"], positions["?"]])
        if len(query) == 1:
            states = {code: [] for code in CODES}
            for row in rows:
                states[state(row, key)].append(row["number"])
            _check("families", key, families[key]["states"], states)
        else:
            evidence = pairs[i - len(features)]["evidence"]
            _check("relationships", key, [evidence["cells"]["both"], evidence["joint_absent"],
                                          evidence["joint_unresolved"]], expected)
            trial = findings["+".join(sorted(query))]["galleries"][name]
            _check("discovery", key, [trial["support"], trial["contrary"], trial["unresolved"]], expected)
        subset = [code for row, code in zip(rows, codes) if row["lower"] == plan["subset"]]
        summaries.append(dict(features=query, all=_counts(codes), subset=_counts(subset),
                              omit_any_third=_omit_third(codes)))
    return dict(coverage=_coverage(rows, features), features=summaries[:len(features)],
                pairs=summaries[len(features):])


def overview(data, plan, results):
    try:
        galleries = {g["id"]: _gallery(g, i, data["features"], plan, results)
                     for i, g in enumerate(data["galleries"])}
        discovery = results["discovery"]
        return dict(subset=plan["subset"], galleries=galleries,
                    trials=discovery["search"]["trials"], ranked=discovery["ranked"],
                    review=discovery["review"],
                    basis="Published positions. Disagreements open. Bounds are counts, not confidence intervals.",
                    omission="Remove any contiguous third of the full gallery. Starts are one-based "
                             "witnesses for the low and high counts separately.")
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError("Incomplete gallery analysis") from exc
