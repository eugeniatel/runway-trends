"""D44, D64–68 and D175–179. Conditions on language are separate from replay."""

from .replay import CASES, distinct_ids, dump, text, differences


# These are questions for investigation. A matched replay cannot resolve them.
CHALLENGES = {
    "composition": ("Visibility or repeated designs could drive the observed frequencies.",
                    "Inspect unresolved regions independently and compare distinct design groupings."),
    "cooccurrence": ("A shared owner, constant feature or incompatible state could explain the overlap.",
                     "Check the matched participants, states and both conditional denominators."),
    "sequence": ("Editing, a gap or another admissible order could change the apparent pattern.",
                 "Trace neighbors in continuous views and repeat the comparison across complete orders."),
    "families": ("Repeated styling or a common detail could mimic shared construction.",
                 "Check concealed joins and competing groupings in independent views."),
    "discovery": ("Selective visibility or the search itself could produce this candidate.",
                  "Reconstruct the full selection and review missed cases in independent evidence."),
}


def report(q):
    return q["payload"]["reports"][q["scenario"]]


def profile(q):
    """One independently recalculated marginal. Never convert a description to prevalence."""
    data, chosen = q["payload"], report(q)
    counts = chosen["counts"]
    testable = not chosen["withheld_reason"] and bool(counts["eligible"])
    usable = testable and bool(counts["resolved"])
    alternatives = {}
    statuses = {m["unit_id"]: m["status"] for m in chosen["members"]}
    for name, other in data["reports"].items():
        if name == q["scenario"]:
            continue
        changed = [m["unit_id"] for m in other["members"]
                   if statuses.get(m["unit_id"]) != m["status"]]
        alternatives[name] = dict(changed_members=changed, counts=other["counts"],
                                  assignment=other["assignment"], withheld_reason=other["withheld_reason"])
    # Member IDs can stand for groups of related slots. Keep the full chain
    # in context.questions, indexed by alias, scenario, member and slot_id.
    described = sorted({s["appearance_id"] for s in chosen["opportunities"]
                        if not s["exclusion"] and s["source"] == "adjudication"
                        and s["status"] in ("present", "absent")})
    return dict(pin=q["pin"], scenario=q["scenario"], basis=data["basis"],
                feature_id=data["feature_id"], question=data["question"], scope=data["scope"],
                unit=data["unit"], target_unit=data["target_unit"], value=data["value"],
                qualifier=data["qualifier"], family_id=data["family_id"],
                counts=counts, testable=testable, resolved=usable,
                withheld_reason=chosen["withheld_reason"], exclusions=chosen["exclusions"],
                gaps=chosen["gaps"], assignment=chosen["assignment"], alternatives=alternatives,
                described=described, uncertainty=data["uncertainty"],
                variation=("both_outcomes_observed" if usable and counts["present"] and counts["absent"]
                           else "not_established"))


def check_notes(notes):
    if not isinstance(notes, dict):
        raise ValueError("Challenge entries must be objects")
    labels = ("wording", "claim_type", "scope", "design_relevance", "evidence_needed",
              "nearest_counterexample", "impact", "review_cost", "parent", "added_information")
    if set(notes) - {*labels, "alternatives", "sensitivity", "cases", "counts", "selection"}:
        raise ValueError("Unsupported challenge field. Keep search notes in history")
    for key in labels:
        if key in notes:
            text(notes[key])
    for key in ("alternatives", "sensitivity"):
        if key in notes:
            distinct_ids(notes[key])
    if "cases" in notes:
        if not isinstance(notes["cases"], dict) or set(notes["cases"]) != set(CASES):
            raise ValueError("An explicit case claim needs all three roles")
        for values in notes["cases"].values():
            distinct_ids(values)
    if "counts" in notes:
        if not isinstance(notes["counts"], dict):
            raise ValueError("Expected counts by question")
        for counts in notes["counts"].values():
            if not isinstance(counts, dict) or not {"eligible", "present"} <= counts.keys():
                raise ValueError("A marginal assertion requires present and eligible")
    if "selection" in notes:
        mode = notes["selection"]
        if mode not in ("systematic", "exploratory", "unknown"):
            raise ValueError("Unknown selection mode")


def challenge(item, notes, profiles, comparisons):
    """Test explicit assertions, never infer meaning or approval from quoted prose."""
    module = item["module"]
    alternative, check = CHALLENGES[module]
    issues, cautions = [], []
    summary = item["summary"]
    if module == "cooccurrence":
        if not (summary.get("joint") or {}).get("eligible"):
            issues.append("No eligible joint comparison")
        if summary.get("contrast_limits"):
            cautions.append("The eligible comparison cannot establish dependence")
        if summary.get("timing") == "across_states":
            cautions.append("Evidence across states cannot establish simultaneous presence")
        if any(summary.get("unmatched", {}).values()):
            cautions.append("Some participants have no matched opportunity")
    elif module == "sequence":
        if not any(s["spans"] for s in summary["scenarios"]):
            issues.append("No intact order span for the requested comparison")
        if summary["stability"]["changed"]:
            cautions.append("Order scenarios change the sequence reading")
        if any(s["kind"] == "hypothetical" for s in summary["scenarios"]):
            cautions.append("Hypothetical scenarios cannot establish observed order")
    elif module == "composition":
        if "description" in summary and not summary["description"]["used"]:
            issues.append("No comparable descriptions")
        if "visual_coverage" in summary:
            cautions.append("Check the supplied tracing and camera assumptions independently")
        if summary.get("coverage", {}).get("no_member"):
            cautions.append("Some registered appearances have no roster member")
    elif module == "families":
        cautions.append("Groupings and transformation references are provisional")
    elif module == "discovery":
        if not summary["diversity"]:
            issues.append("Diversity is withheld. Reassess any supported trials separately")
        if summary["alternatives"] and any(
                s["highlights"] != summary["highlights"] for s in summary["alternatives"]):
            cautions.append("Alternative settings change a selected result")
        if summary.get("outside_population"):
            cautions.append("The selected population omits registered appearances")
    if notes.get("scope") == "selected":
        cautions.append("Keep selected examples separate from full-roster estimates")
    if notes.get("scope", "observed") not in ("observed", "selected"):
        issues.append("A wider population requires separate evidence")
    if notes.get("claim_type", "description") != "description":
        issues.append("Only a scoped descriptive comparison can enter this draft")
    if notes.get("parent") and not notes.get("added_information"):
        cautions.append("Specify what the narrower comparison adds")
    if not notes.get("alternatives") or not notes.get("evidence_needed"):
        cautions.append("Supply a case-specific alternative and an independent check")
    if notes.get("wording") in notes.get("alternatives", []):
        issues.append("A restatement is not a competing explanation")
    if notes.get("nearest_counterexample") and notes["nearest_counterexample"] not in item["counterexamples"]:
        issues.append("Named exception missing from replayed contrary cases")
    if item["counterexamples"] and not notes.get("nearest_counterexample"):
        cautions.append("Compare the contrary cases before selecting the nearest exception")
    if "cases" in notes:
        for role in CASES:
            if set(notes["cases"][role]) != set(item[role]):
                issues.append("Case assertion disagrees with " + role)
    for alias, asserted in notes.get("counts", {}).items():
        p = profiles.get(alias)
        if not p or not p["testable"]:
            issues.append("No marginal estimate for " + alias)
        elif any(k not in p["counts"] or dump(p["counts"][k]) != dump(v)
                 for k, v in asserted.items()):
            issues.append("Numerator, denominator or coverage mismatch for " + alias)
    if item["unresolved"]:
        cautions.append("Unresolved appearance pointers remain")
    if not item["support"] and not item["counterexamples"]:
        issues.append("No resolved appearance cases for the proposed comparison")
    for alias, p in profiles.items():
        counts = p["counts"]
        if p["withheld_reason"]:
            cautions.append("Prevalence withheld for " + alias)
        if not counts["eligible"]:
            issues.append("No eligible denominator for " + alias)
        elif not p["resolved"] and not (p["withheld_reason"] and p["described"]):
            issues.append("No resolved input for " + alias)
        if counts["unresolved"] or p["gaps"]:
            cautions.append("Review missing or disputed evidence for " + alias)
        if p["basis"] == "claim":
            cautions.append("Keep attributed evidence separate for " + alias)
        elif counts["eligible"] and counts["adequate"] != counts["eligible"]:
            cautions.append("Incomplete documented visual coverage for " + alias)
        if p["assignment"]:
            cautions.append("Eligibility depends on the chosen assignment for " + alias)
        if module in ("cooccurrence", "discovery") and p["variation"] != "both_outcomes_observed":
            cautions.append("Variation or contrast is unestablished for " + alias)
    if any(not c["checked"] for c in comparisons):
        cautions.append("Some proposed comparisons could not be replayed")
    if any(c.get("changed") for c in comparisons):
        cautions.append("A comparison changes the evidence or summary")
    return dict(issues=issues, cautions=cautions, competing_explanation=alternative,
                independent_check=check)


def compare(item, notes, verified):
    """Sensitivity and narrower claims are links, not votes or independent replications."""
    comparisons = []
    links = [(key, "sensitivity") for key in notes.get("sensitivity", ())]
    if "parent" in notes:
        links.append((notes["parent"], "parent"))
    for key, role in links:
        other = verified.get(key)
        row = dict(role=role, source_id=key, checked=False)
        if other and other["id"] != item["id"]:
            diff = differences(item, other)
            shared = sorted(set(item["question_ids"]) & set(other["question_ids"]))
            row.update(checked=True, shared_questions=shared, differences=diff,
                       changed=bool(diff["summary_fields"] or any(k in diff for k in CASES)),
                       shared_support=sorted(set(item["support"]) & set(other["support"])),
                       added_support=sorted(set(item["support"]) - set(other["support"])),
                       limit="Compare definitions and populations before interpreting differences.")
        comparisons.append(row)
    return comparisons


def priority(finding):
    """Two editorial queues with ties. No numerical weighting or frequency cutoffs."""
    audit = finding["replay"]
    review = finding.get("challenge", {})
    cautions, issues = review.get("cautions", []), review.get("issues", [])
    notes = finding["notes"]
    common = dict(id=finding["id"], source_id=finding["source_id"])
    if finding.get("duplicate_of"):
        why = ["Same claim as " + finding["duplicate_of"] + ". Adds no independent support."]
        return dict(common, tier="duplicate", reasons=why), dict(common, tier="duplicate", reasons=why)
    if audit["issues"] or issues:
        ready, grounds = "hold", audit["issues"] + issues
    elif cautions:
        ready, grounds = "qualified", cautions
    else:
        ready, grounds = "bounded", ["Replayed counts and cases with documented challenges."]
    if audit["status"] != "matched" or audit["issues"]:
        action = "defer" if audit["pending_context"] else "reconstruct"
        reasons = audit["issues"]
    elif issues or cautions:
        action = "targeted_review" if notes.get("evidence_needed") else "seek_evidence"
        reasons = issues + cautions
    else:
        action, reasons = "routine_audit", ["Include in an independent review of whole appearances."]
    return (dict(common, tier=ready, reasons=grounds,
                 design_relevance_proposed=notes.get("design_relevance")),
            dict(common, tier=action, reasons=reasons, proposed_impact=notes.get("impact"),
                 evidence_needed=notes.get("evidence_needed", review.get("independent_check")),
                 proposed_cost=notes.get("review_cost")))


def queues(findings):
    synthesis = ("bounded", "qualified", "hold", "duplicate")
    investigation = ("reconstruct", "targeted_review", "seek_evidence", "routine_audit", "defer", "duplicate")
    queues = [priority(f) for f in findings]
    return dict(synthesis=sorted([s for s, _ in queues], key=lambda x: synthesis.index(x["tier"])),
                investigation=sorted([r for _, r in queues], key=lambda x: investigation.index(x["tier"])))
