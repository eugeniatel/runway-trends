"""D45, D63–68 and D175–180. Read-only drafts for one collection.

    from runway_core import synthesis
    request = {"results": [result], "challenges": {result["id"]: {
        "wording": "The arrangement recurs in selected appearances.",
        "scope": "selected", "claim_type": "description", "selection": "exploratory",
        "alternatives": ["The same base design may have been presented twice."],
        "evidence_needed": "Compare joins in independently matched rear views."}}}
    provisional = synthesis.analyze(dataset, request)
    draft = synthesis.verify(db, dataset, request)  # or analyze(..., db=db)

Pass the unmodified producer results and the original collection.build snapshot,
enriched via sequence.with_orders for orders and families.with_transitions
for witnessed styling changes where needed. Use a migrated work
connection outside a transaction. verify rebuilds the snapshot, replays each
distinct allowlisted request and compares entire JSON results by ID. A match
checks reproducibility only. No prose, review, selection or pin submitted by
the caller establishes truth. Use the returned revision and changes(before,
after, reason=...) to link immutable copies kept by the caller. No writes.

Optional challenge fields by source result ID:
* wording, scope (observed or selected), claim_type (description), selection
  (systematic, exploratory, unknown), alternatives (list of explanations),
  nearest_counterexample (appearance ID), evidence_needed, design_relevance,
  impact and review_cost are proposals. Wider scopes and stronger claims stay open.
* counts maps a question alias to its asserted Phase 5 marginal (present,
  eligible and optional additional count fields). cases provides all three
  proposed appearance lists. Both are checked independently of free text.
* sensitivity lists other submitted result IDs. parent names a broader finding
  and added_information explains the narrower claim. Neither adds replications.

Optional request.history lists search records, including unsuccessful searches
and decisions made after inspecting results. Optional request.dominance lists
two or more aliases to compare on the same eligible visual appearance roster.
Only the submitted search is known. Ties in each priority tier keep input order.

Trace sections via finding_id to results, then index into request.results for
the exact proposal. replay.run indexes replays (including omitted results and
limitations). question_ids index profiles and context.questions. Follow the
selected report's members through slots to opportunities and payload.inputs
for the adjudication, view, source and competing readings. Historical or
excluded inputs are retained for audit only. Unverified data is never used
for a declarative statement. Empty sections mean no draft was supported.
Each finding carries the full synthesis request for replay. Its case lists
refer only to matched evidence, never the proposed counts of an unverified
finding. Use the top-level request and index to inspect those proposals.
"""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from ..observations.definitions import EDITION
from ..observations.storage import atomic, text
from .assessment import challenge, check_notes, compare, profile, queues
from .draft import sections
from .replay import CASES, Replay, digest, distinct_ids, snapshot

__all__ = ["analyze", "verify", "changes"]

METHOD = "synthesis-v1/sha256:" + digest({
    path.name: sha256(path.read_bytes()).hexdigest()
    for path in Path(__file__).resolve().parent.glob("*.py")})

LIMITS = [
    "One event and the stated opportunities only. A selected example cannot establish prevalence.",
    "Missing classifications, disputed eligibility and order scenarios are separate uncertainties.",
    "No independent validation, causal explanation, equivalence, trend or adoption claim.",
    "Reproduction cannot confirm wording, authenticate reviewers or recover an undisclosed search.",
    "Search history and challenge notes are supplied proposals. Check assumptions independently.",
    "A revision records this read snapshot. Rebuild and replay after inputs or methods change.",
]


def _prepare(dataset, request):
    data, spec = snapshot(dataset), snapshot(request)
    if not isinstance(data, dict) or not isinstance(data.get("questions"), dict):
        raise ValueError("Expected a collection dataset")
    text(data.get("event_id"))
    if sorted(distinct_ids(data.get("appearances"))) != data["appearances"]:
        raise ValueError("Expected the registered appearances sorted by ID")
    if not isinstance(spec, dict) or not isinstance(spec.get("results"), list):
        raise ValueError("Expected a list of proposed results")
    if set(spec) - {"results", "challenges", "history", "dominance"}:
        raise ValueError("Unexpected synthesis request field")
    ids = set()
    for row in spec["results"]:
        if not isinstance(row, dict):
            raise ValueError("Expected a proposed result object")
        text(row.get("id"))
        ids.add(row["id"])
    notes = spec.get("challenges", {})
    if not isinstance(notes, dict) or notes.keys() - ids:
        raise ValueError("Challenges must refer to submitted IDs")
    for value in notes.values():
        check_notes(value)
    if not isinstance(spec.get("history", []), list):
        raise ValueError("Search history must be an array")
    if "dominance" in spec:
        aliases = distinct_ids(spec["dominance"])
        if len(aliases) < 2 or aliases - data["questions"].keys():
            raise ValueError("Compare two or more distinct measurement aliases")
    return data, spec


def _findings(session, spec):
    rows = spec["results"]
    signatures = defaultdict(set)
    for row in rows:
        signatures[row["id"]].add(digest(row))
    audits = [session.check(row) for row in rows]
    verified = {}
    for row, audit in zip(rows, audits):
        if len(signatures[row["id"]]) > 1:
            audit["issues"].append("Conflicting proposals share an identifier")
        if audit["status"] == "matched" and not audit["issues"]:
            verified[row["id"]] = row
    profiles = {alias: profile(session.data["questions"][alias])
                for alias in sorted({a for row in verified.values() for a in row["question_ids"]})}

    batch = digest([METHOD, session.data, spec, session.error])
    findings, seen, wording, submitted = [], {}, {}, {}
    for index, (row, audit) in enumerate(zip(rows, audits)):
        key = row["id"]
        notes = spec.get("challenges", {}).get(key, {})
        mode = "unknown"
        if key in verified:
            source_mode = {"composition": "systematic",
                           "discovery": ("systematic" if row["request"].get("mode") == "fixed"
                                         else "exploratory"),
                           "cooccurrence": row["request"].get("purpose", "systematic")}.get(row["module"])
            mode = notes.get("selection", source_mode or "unknown")
            if source_mode == "exploratory":
                mode = source_mode
        finding = dict(id="draft-" + digest([batch, index]), source_id=key, index=index,
                       kind="finding", module="synthesis", request=spec,
                       question_ids=[], pins=[], support=[], counterexamples=[], unresolved=[],
                       status="provisional", replay=audit, notes=notes, draft=None,
                       proposed_wording=notes.get("wording", row.get("wording")),
                       wording_status="unverified", selection=mode, independent_validation="not_evaluated")
        findings.append(finding)
        if key not in verified:
            signature = digest(row)
            if signature in submitted:
                finding["duplicate_of"] = submitted[signature]
            submitted.setdefault(signature, finding["id"])
            continue
        aliases = row["question_ids"]
        inputs = {a: profiles[a] for a in aliases}
        comparisons = compare(row, notes, verified)
        checks = challenge(row, notes, inputs, comparisons)
        if mode == "unknown":
            checks["cautions"].append("How this comparison was selected remains open")
        if mode == "exploratory":
            checks["cautions"].append("Exploratory selection needs separate confirmation")
        if row["module"] == "sequence":
            checks["cautions"].append("Keep the stated order and missing-position assumptions")
        out = session.log[audit["run"]]["output"]
        finding.update(question_ids=aliases, pins=row["pins"],
            **{field: row[field] for field in CASES},
            challenge=checks, comparisons=comparisons, limitations=out["limitations"],
            assessments=dict(magnitude=dict(run=audit["run"], result_id=key, field="summary"),
                statistical_evidence="inapplicable_to_description",
                reliability="Replay checks arithmetic and membership. Independent error remains unknown.",
                design_relevance_proposed=notes.get("design_relevance")))
        if checks["issues"]:
            continue
        identity = digest([row["module"], row["kind"], row["summary"],
                           row["pins"], *[sorted(row[k]) for k in CASES]])
        if identity in seen:
            finding["duplicate_of"] = seen[identity]
            continue
        seen[identity] = finding["id"]
        if notes.get("wording"):
            phrase = " ".join(notes["wording"].casefold().split())
            if phrase in wording:
                finding["same_wording_as"] = wording[phrase]
                checks["cautions"].append("Shared wording across comparisons needs reconciliation")
            wording[phrase] = finding["id"]
        finding["status"] = "bounded_draft"
    return findings, profiles


def _analyze(data, spec, db):
    session = Replay(db, data)
    findings, profiles = _findings(session, spec)
    context = session.data if not session.error else None
    limits = LIMITS + ([session.error] if session.error else session.data.get("limitations", []))
    draft = sections(context, findings, profiles, spec)
    for f in findings:
        # Empty lists on an unverified finding mean there is no checked
        # evidence. The request preserves the submitted cases verbatim.
        f["summary"] = dict(status=f["status"], conclusion=f["draft"], selection=f["selection"],
                            independent_validation=f["independent_validation"],
                            marginal_context={k: profiles[k] for k in f["question_ids"]})
    output = dict(event_id=data["event_id"], method=METHOD, methodology=EDITION,
                  status="draft", request=spec, context=context,
                  submitted_context_hash=digest(data), profiles=profiles, results=findings,
                  sections=draft, priorities=queues(findings), replays=session.finish(),
                  limitations=limits, validation=dict(independent="not_evaluated",
                      levels=["observation", "relationships", "measurement", "structure",
                              "discovery", "synthesis"],
                      disagreement=None, recall=None, review_effort=None,
                      search_coverage="Only replayed requests and the declared history are available."))
    if context is None:
        output["unverified_context"] = data
    output["revision"] = digest(output)
    return output


@atomic
def _verify(db, data, request):
    return _analyze(data, request, db)


def verify(db, dataset, request):
    """Recheck and replay from a fresh, isolated work-database snapshot."""
    if db.in_transaction:
        raise ValueError("Use a fresh read outside existing transactions")
    return _verify(db, *_prepare(dataset, request))


def analyze(dataset, request, *, db=None):
    """Create an explicitly provisional review packet, or replay with db supplied."""
    if db is not None:
        return verify(db, dataset, request)
    data, spec = _prepare(dataset, request)
    return _analyze(data, spec, None)


def changes(before, after, *, reason):
    """D45 comparison of two retained drafts. Digests check consistency, never authority."""
    text(reason)
    if before["event_id"] != after["event_id"]:
        raise ValueError("Revisions must describe the same event")
    for draft in (before, after):
        if draft["revision"] != digest({k: v for k, v in draft.items() if k != "revision"}):
            raise ValueError("Modified revision. Recompute the draft")
    changed = sorted(k for k in before.keys() | after.keys() if k != "revision"
                     and digest(before.get(k)) != digest(after.get(k)))
    # A proposal stays in the audit trail even when its draft loses support.
    # Compare the supported sets separately from the full reassessment queue.
    prior = {f["source_id"] for f in before["results"]}
    current = {f["source_id"] for f in after["results"]}
    def supported(packet):
        return {f["source_id"] for f in packet["results"] if f["status"] == "bounded_draft"}

    old, new = supported(before), supported(after)
    left, right = before["profiles"], after["profiles"]
    questions = sorted(k for k in left.keys() | right.keys()
                       if digest(left.get(k)) != digest(right.get(k)))
    # A changed selection or context can affect ordering and language even
    # if displayed totals agree. Reassess conservatively across the packet.
    return dict(previous=before["revision"], replacement=after["revision"], reason=reason,
                changed=changed, changed_questions=questions, added=sorted(new - old),
                withdrawn=sorted(old - new), reassess=sorted(prior | current) if changed else [])
