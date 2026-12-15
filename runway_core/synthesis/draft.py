"""D180 draft sections. Only calculated statements enter the narrative."""

from .assessment import report

SECTIONS = ("composition", "dominant_characteristics", "relationships", "internal_structure",
            "variation_and_transformation", "exceptions", "interpretation")

BY_MODULE = dict(composition="composition", cooccurrence="relationships",
                 sequence="internal_structure", families="variation_and_transformation",
                 discovery="dominant_characteristics")


def marginal(alias, p):
    """D44 label the question by reference, keeping user-provided labels out of prose."""
    c = p["counts"]
    grain = c["opportunity"] if p["unit"] == "target" else p["unit"]
    prefix = "Attributed" if p["basis"] == "claim" else "Visual"
    scope = f"{prefix} evidence at the {grain.replace('_', ' ')} level"
    if p["withheld_reason"]:
        text = f"{scope} permits no prevalence estimate under this counting policy."
    elif not c["eligible"]:
        text = f"{scope} has an empty eligible population. The rate is undefined."
    else:
        text = (f"{scope} resolves {c['resolved']} of {c['eligible']} eligible units. "
                f"{c['present']} are positive, {c['absent']} negative and {c['unresolved']} unresolved.")
    return dict(question_id=alias, scenario=p["scenario"], statement=text,
                population="Full measurement roster under the chosen eligibility assignment.")


def _description(item, profiles):
    """Use a small typed projection of a *matched* result. Never promote its prose."""
    module, summary = item["module"], item["summary"]
    if module == "composition":
        alias, = item["question_ids"]
        if item["kind"] == "prevalence":
            p = profiles[alias]
            return dict(marginal(alias, p), counts=p["counts"])
        if "visual_coverage" in summary:
            area = summary["visual_coverage"]
            return dict(statement=f"The supplied tracings cover {area['usable']} of "
                        f"{area['eligible']} eligible appearances under the specified protocol.",
                        measure={k: area[k] for k in ("equal_look", "pooled", "eligible_sensitivity")})
        values = summary["description"]
        return dict(statement=f"Comparable descriptions cover {values['used']} of "
                    f"{values['eligible']} eligible members. Distribution shares apply to those values only.",
                    measure={k: v for k, v in values.items() if k not in ("records", "gaps")})
    if module == "cooccurrence":
        joint = summary["joint"]
        return dict(statement=f"Within {joint['eligible']} eligible opportunities, "
                    f"{joint['present']} meet the joint condition, {joint['absent']} do not "
                    f"and {joint['unresolved']} remain unresolved. Dependence is untested.",
                    measure={k: summary[k] for k in ("unit", "timing", "joint", "cells", "side_comparison",
                                                     "left_given_right", "right_given_left", "contrast_limits")})
    if module == "sequence":
        orders = summary["scenarios"]
        stable = summary["stability"]
        n = sum(bool(s["spans"]) for s in orders)
        changes = ("Some measurements change across the examined orders." if stable["changed"] else
                   "The examined orders cannot establish meaningful stability.")
        return dict(statement=f"{n} of {len(orders)} specified orders permit analysis within intact spans. "
                    + changes, measure={k: stable[k] for k in ("invariant", "changed", "examined", "omitted")},
                    orders=[{k: s[k] for k in ("name", "kind", "positions", "assignments",
                                               "withheld_reason")} for s in orders])
    if module == "families":
        c = summary["coverage"]
        if item["kind"] == "families":
            return dict(statement=f"{c['candidate_members']} candidates were compared across "
                        f"{c['measured_groups']} proposed groups. Membership can overlap.",
                        measure={k: summary[k] for k in ("coverage", "profiles", "overlapping_memberships")},
                        groupings=summary.get("groupings", {}),
                        sensitivity=summary.get("sensitivity", []))
        links = summary["links"]
        changed = sum(link["status"] == "contrast" for link in links.values())
        return dict(statement=f"{c['complete_links']} of {c['requested_links']} directed comparisons "
                    f"are complete. {changed} show a contrast relative to the selected reference.",
                    measure={name: {k: row[k] for k in ("status", "reference", "target", "invariant",
                                                       "changed", "unassessable", "relationship",
                                                       "direction_basis", "transition", "disputed",
                                                       "substitution") if k in row}
                             for name, row in links.items()})
    search = summary.get("search", {})
    diversity = summary["diversity"]
    trials = search.get("trials", [])
    return dict(statement=f"{len(diversity['complete'])} of {len(summary['population'])} selected "
                f"appearances have complete classifications across these categories. "
                f"The recorded search covers {len(trials)} combinations.",
                population=summary["population"], outside_population=summary["outside_population"],
                measure=dict(richness=diversity["observed_richness"], allocation=summary["settings"]["allocation"],
                             metrics=diversity["distribution"]["metrics"], outcomes=search.get("outcomes"),
                             alternatives=[s["highlights"] for s in summary["alternatives"]]))


def _dominance(aliases, profiles, context):
    """Conservative D44 ordering among explicitly selected, comparable appearance rates."""
    populations, ranges = [], {}
    for key in aliases:
        p = profiles.get(key)
        if not p or p["unit"] != "appearance" or not p["testable"] or p["basis"] != "visual":
            return dict(status="undefined", reason="Need replayed visual appearance rates for every question.")
        members = report(context["questions"][key])["members"]
        populations.append({m["appearance_id"] for m in members if m["status"] != "not_applicable"})
        counts = p["counts"]
        ranges[key] = [counts["present"], counts["present"] + counts["unresolved"]]
    definitions = {tuple(profiles[key][field] for field in ("feature_id", "qualifier", "value", "family_id"))
                   for key in aliases}
    if len(definitions) != len(aliases):
        return dict(status="incomparable", reason="Repeated aliases of one proposition add no contrast.")
    if any(pop != populations[0] for pop in populations):
        return dict(status="incomparable", reason="Eligible appearances differ.")
    leaders = [k for k, (low, _) in ranges.items() if all(
        low > high for other, (_, high) in ranges.items() if other != k)]
    exact = all(low == high for low, high in ranges.values())
    if exact:
        leaders = [k for k, (low, _) in ranges.items() if low == max(x[0] for x in ranges.values())]
    return dict(status=("tie" if len(leaders) > 1 else "lead" if leaders else "unresolved"),
                leaders=leaders, eligible=sorted(populations[0]), count_ranges=ranges,
                limit="Among the named questions and selected assignments only. Overlap can leave a lead open.")


def sections(context, findings, profiles, request):
    sections = {name: [] for name in SECTIONS}
    sources = {}
    for finding in findings:
        if finding["status"] != "bounded_draft":
            continue
        item = request["results"][finding["index"]]
        key = finding["id"]
        # A local search, a list of pairs or a directed example need not
        # describe the full marginal roster. Retain the ledger as background.
        restricted = (item["summary"].get("outside_population")
                      or item["kind"] == "transformations"
                      or item["request"].get("unit") == "participant_pair"
                      or finding["notes"].get("scope") == "selected")
        if not restricted:
            for alias in item["question_ids"]:
                sources.setdefault(alias, []).append(key)
        body = dict(finding_id=key, source_id=item["id"], kind=item["kind"],
                    question_ids=item["question_ids"], **_description(item, profiles))
        finding["draft"] = body
        sections[BY_MODULE[item["module"]]].append(body)
        if item["module"] == "discovery":
            for trial in item["summary"].get("search", {}).get("trials", []):
                nearest = trial.get("nearest_counterexamples")
                if nearest:
                    sections["exceptions"].append(dict(finding_id=key, trial=trial["trial"],
                        nearest_counterexamples=nearest, appearance_ids=sorted(nearest),
                        statement="These complete cases lack the fewest traits in the combination."))
        if item["counterexamples"]:
            sections["exceptions"].append(dict(finding_id=key,
                appearance_ids=item["counterexamples"],
                statement="These contrary cases limit the proposed reading within its stated scope."))
        challenge = finding["challenge"]
        sections["interpretation"].append(dict(finding_id=key, status="open",
            hypothesis=challenge["competing_explanation"], check=challenge["independent_check"],
            proposed_alternatives=finding["notes"].get("alternatives", [])))
    covered = {entry.get("question_id") for entry in sections["composition"]}
    for alias, keys in sources.items():
        if alias in covered:
            continue
        sections["composition"].append(dict(marginal(alias, profiles[alias]), finding_ids=keys))
    if "dominance" in request and context is not None:
        names = request["dominance"]
        result = _dominance(names, {k: profiles[k] for k in sources}, context)
        sections["dominant_characteristics"].append(dict(result, question_ids=names,
            finding_ids=sorted({key for alias in names for key in sources.get(alias, [])})))
    return sections
