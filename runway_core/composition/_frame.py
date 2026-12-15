"""One frozen counting policy and one selected eligibility scenario."""

from collections import Counter
from dataclasses import dataclass


def ratio(a, b):
    return a / b if b else None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _index(rows):
    index = {s["slot_id"]: s for s in rows}
    require(len(index) == len(rows), "Duplicate slot")
    return index


def _conditional(counts, visual):
    """D148. Visibility is selective and can leave a comparison undecided."""
    if counts.get("withheld_reason") or not counts["eligible"]:
        return None
    n, positive, resolved = counts["observable"], counts["present"], counts["resolved"]
    return dict(resolved=dict(present=positive, denominator=resolved, share=counts["resolved_share"]),
                observable=dict(present=positive, denominator=n, unresolved=n - resolved,
                                minimum=ratio(positive, n), maximum=ratio(positive + n - resolved, n),
                                resolution=ratio(resolved, n)) if visual else None)


def _check_input(p, row):
    from ..observations.storage import token

    require(row["stage"] == "adjudication" and all(
        row[k] == p[k] for k in ("feature_id", "basis", "qualifier", "family_id")),
        "Mixed stages or questions")
    if row["source"] != "adjudication":
        # A stale or unsupported head can retain its original value for
        # diagnostics. Only its effective not_examined status may contribute.
        require(row["status"] == "not_examined", "Unsupported reading")
        return
    token(row["revision_id"])
    require(row["origin"] == "human" and row["rule_revision"] == p["rule_revision"]
            and row["review_pins"] and set(row["current_review_pins"]) == set(row["review_pins"])
            and row["recorded_status"] == row["status"], "Expected current reviewed adjudication")
    if row["status"] in ("present", "absent"):
        if p["basis"] == "visual":
            require(any(e["visibility"] == "clear" and e["role"] == "support"
                        for e in row["evidence"]), "Missing supporting view")
        else:
            require(row["claim_pins"], "Missing attributed source")
        if row["status"] == "absent":
            require(row["negative_coverage"], "Unsupported absence")


@dataclass
class Frame:
    event: str
    appearances: list
    question: dict
    payload: dict
    report: dict
    inputs: dict
    opportunities: dict

    def active(self, member):
        return [self.inputs[key] for key in member["slots"]
                if self.opportunities[key]["exclusion"] is None]

    def eligible(self):
        return [m for m in self.report["members"] if m["status"] != "not_applicable"]

    def _evidence(self, key):
        from ..dependencies import observation

        row, slot = self.inputs[key], self.opportunities[key]
        # Historical IDs stay traceable even if that head is a gap. Do
        # not pass on a stale value, clue or origin as supporting evidence.
        fields = ("appearance_id", "target_id", "entity_id", "entity_kind", "owner_id", "subject_id",
                  "opportunity_key", "participants", "predicate", "region", "state_id", "side",
                  "status", "trait_status", "exclusion", "source", "adequate", "inspected")
        link = {k: slot[k] for k in fields if k in slot}
        link.update(eligibility=row["eligibility"], assessments=row["assessments"])
        if row["revision_id"] is not None:
            link["observation_pin"] = observation(self.event, row["revision_id"])
        if "independence_revision" in row:
            link["independence_pin"] = observation(self.event, row["independence_revision"])
        if row["source"] == "adjudication":
            link.update({k: row[k] for k in ("origin", "recorded_status", "run_id", "evidence",
                                              "negative_coverage", "alternatives", "uncertainty",
                                              "missing", "value")})
            link["claims"] = [observation(self.event, r, kind="claim") for r in row["claim_pins"]]
            link["reviews"] = [observation(self.event, r) for r in row["review_pins"]]
        return link

    def summary(self):
        p, q, r = self.payload, self.question, self.report
        counts = r["counts"]
        looks = {m["appearance_id"] for m in self.eligible()}
        represented = {m["appearance_id"] for m in r["members"]}
        coverage = {k: counts[k] for k in (
            "eligible", "observable", "resolved", "adequate", "assessed", "evidence_coverage",
            "inspection_completion", "unresolved", "unresolved_share", "missing_ids")}
        coverage.update(resolution=counts["coverage"], registered_looks=len(self.appearances),
                        eligible_looks=len(looks),
                        no_member=sorted(set(self.appearances) - represented),
                        only_inapplicable=sorted(represented - looks))
        grain = p["unit"]
        if grain in ("target", "pair", "side"):
            grain = p["policy"]["opportunity"]
        summary = {k: p[k] for k in (
            "question", "scope", "level", "unit", "target_unit", "basis", "feature_id", "value",
            "qualifier", "family_id", "rule_revision", "methodology", "roster_revision", "policy",
            "population_basis", "uncertainty", "coverage_basis")}
        summary.update(grain=grain, scenario=q["scenario"], assignment=r["assignment"],
                       available_scenarios=sorted(p["reports"]), measurement_method=q["method"],
                       source_versions=q["source_versions"], counts=counts, coverage=coverage,
                       conditional=_conditional(counts, p["basis"] == "visual"),
                       withheld_reason=r["withheld_reason"], members=r["members"],
                       excluded=[m["unit_id"] for m in r["members"] if m["status"] == "not_applicable"],
                       exclusions=r["exclusions"], gaps=r["gaps"],
                       evidence={k: self._evidence(k) for k in sorted(self.inputs)})
        if "side_opportunity_status" in r:
            summary["side_opportunity_status"] = r["side_opportunity_status"]
        return summary


def select(dataset, alias):
    """Check the supplied snapshot. Its live validity belongs to collection.build."""
    from .. import dependencies
    from ..measurement.counts import _members, _opportunity
    from ..measurement.units import OWNERS, validate_units
    from ..observations.definitions import EDITION
    from ..observations.storage import text, token

    event, appearances = dataset["event_id"], dataset["appearances"]
    text(event, alias, *appearances)
    require(isinstance(appearances, list) and appearances == sorted(set(appearances)),
            "Expected the registered appearance IDs once, sorted")
    require(alias in dataset["questions"], "Unknown question")
    q = dataset["questions"][alias]
    p = q["payload"]
    token(q["revision"])
    token(q["pin"]["revision"])
    require(q["current"] is True and not q["invalid"] and q["kind"] == "measurement"
            and q["pin"] == dependencies.measurement(event, q["revision"])
            and q["parent_pin"] == dependencies.population(event, p["roster_revision"])
            and q["event_id"] == p["event_id"] == event and p["stage"] == "adjudication"
            and p["methodology"] == EDITION and p["basis"] in ("visual", "claim"),
            "Expected a current adjudicated measurement pin for this event")
    require(p["unit"] in {"target", "appearance", "side", "pair", "assembly", *OWNERS},
            "Unsupported counting grain. Design identity requires separate reconciliation.")
    text(q["scenario"])
    require(q["scenario"] in p["reports"], "Unknown eligibility scenario")
    report = p["reports"][q["scenario"]]
    inputs = _index(p["inputs"])
    opportunities = _index(report["opportunities"])
    require(inputs.keys() == opportunities.keys(), "Missing or extra opportunities")
    assignment = report["assignment"]
    disputed = {i["target_id"] for i in inputs.values() if i["eligibility"] == "unknown"}
    require(set(assignment) == disputed and all(type(v) is bool for v in assignment.values()),
            "Incomplete eligibility assignment")
    validate_units(p, p["inputs"])
    for key, row in inputs.items():
        _check_input(p, row)
        require(opportunities[key] == _opportunity(p, row, assignment),
                "Opportunity disagrees with its frozen input or scenario")
    # Verify the Phase 5 grouping without creating a second rollup policy.
    members = report["members"]
    keys = [key for m in members for key in m["slots"]]
    require(len(keys) == len(set(keys)) and set(keys) == inputs.keys()
            and members == _members(p, [opportunities[k] for k in keys]),
            "Members disagree with the frozen slots or counting policy")
    represented = {m["appearance_id"] for m in members}
    require(represented <= set(appearances) and (
        p["unit"] != "appearance" or len(members) == len(represented) == len(appearances)),
        "Inconsistent appearance population")
    counts = report["counts"]
    statuses = Counter(m["status"] for m in members)
    require(all(counts[k] == statuses[k] for k in (
        "present", "absent", "indeterminate", "not_observable", "not_examined",
        "not_applicable", "conflicting")) and counts["unit"] == p["unit"]
        and counts["eligible"] == len(members) - counts["not_applicable"]
        and counts["resolved"] == counts["present"] + counts["absent"]
        and counts["observable"] == counts["resolved"] + counts["indeterminate"] + counts["conflicting"]
        and counts["eligible"] == counts["resolved"] + counts["unresolved"],
        "Counts disagree with selected members")
    withheld = report["withheld_reason"]
    require(withheld == counts.get("withheld_reason")
            and (withheld or not p["policy"]["withheld_reason"]),
            "Inconsistent withholding decision")
    if withheld or not counts["eligible"]:
        require(all(counts[k] is None for k in ("minimum", "maximum", "resolved_share")),
                "Withheld and empty populations cannot carry prevalence estimates")
    else:
        require(counts["minimum"] == counts["present"] / counts["eligible"]
                and counts["maximum"] == (counts["present"] + counts["unresolved"]) / counts["eligible"]
                and counts["resolved_share"] == ratio(counts["present"], counts["resolved"]),
                "Reported proportions disagree with selected counts")
    return Frame(event, appearances, q, p, report, inputs, opportunities)
