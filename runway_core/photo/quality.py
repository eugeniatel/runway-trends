"""Operator-only D35–46 and D174–180 checks for private photograph drafts.

analyze(packet, context) joins the four draft streams to the original roster.
The queue is for investigation. Never issue it as a blind review packet.
rehearse(packet, context, reference) exercises omission accounting on synthetic
binary questions only. Neither entry point reads media, writes or accepts claims.
"""

from collections import Counter, defaultdict
from copy import deepcopy

from ..gallery import evaluation, families
from ..gallery.common import joint, locations, state
from ..gallery.inputs import CODES, normalize, normalize_plan
from ..observations.storage import text
from ..visual import ZONES
from ..visual.adapters import digest, fields

__all__ = ["analyze", "rehearse"]

_STAGES = ("extraction", "components", "regions", "views")

# In operational order. One issue can affect multiple claims at the same
# position. No score or implication of synthesis readiness (D43, D179).
_ACTIONS = {
    "disputed": "Reopen prior readings. Verify scope, match, side and state before adjudication.",
    "different_view_reading": "Check the alternative and its link. Preserve both evidence bases.",
    "withheld_view": "Inspect the view link and reasons for withholding before any reuse.",
    "withheld_answer": "Check the feature-specific reason for withholding this view's answer.",
    "unexamined": "Inspect this question even when another cue already rules out a conjunction.",
    "insufficient": "Defer until a permitted view shows the missing discriminator.",
    "uncertain": "Check the closest competing interpretation and retain supported broader detail.",
    "location_difference": "Check region vocabulary, component boundaries and coverage on the source.",
    "unresolved_link": "Verify a proposed feature link outside the undisputed visible readings.",
    "no_component": "Trace the visible effect in context. It may span several parts or have no owner.",
    "no_region": "Locate the visible cue by feature. Whole-view labels do not locate it.",
    "component_gap": "Inspect unlinked, unlocalized or undescribed components and possible duplicates.",
    "no_components": "Repeat the unrestricted inventory and regional sweep even without proposals.",
    "proxy_gap": "Inspect extraction coverage. Missing proxy output supplies no visual answer.",
    "proxy_abstention": "Check pixel sampling and support separately from the visual questions.",
    "outside_questions": "Check the proposed question and definition before adding it to the roster.",
    "family_challenge": "Review alternative memberships, splits, joins and unproposed correspondences.",
    "reused_source": "Check the source reference and derivative history before separating groups.",
    "negative_audit": "Inspect all relevant areas and sides for this scoped no-cue reading.",
}


def _key(row):
    if type(row["number"]) is not int:
        raise ValueError("Expected an integer position")
    text(row["gallery"], row["sha256"])
    return row["gallery"], row["number"], row["sha256"]


def _list(values):
    if not isinstance(values, list):
        raise ValueError("Expected a list of evidence")
    return values


def _labels(values):
    text(*_list(values))
    return list(values)


def _index(stream, expected, stage):
    indexed = {}
    for row in _list(stream["rows"]):
        key = _key(row)
        if key in indexed or key not in expected:
            raise ValueError("Duplicate or mismatched source in " + stage)
        source = expected[key]
        states = {f: state(source, f) for f in source["tests"]}
        for field, value in (("tests", source["tests"]), ("states", states), ("input_states", states)):
            if field in row and row[field] != value:
                raise ValueError("Stale still readings in " + stage)
        if "conflicts" in row and sorted(row["conflicts"]) != sorted(source["conflicts"]):
            raise ValueError("Stale disputes in " + stage)
        if stage == "views" and "original" in row and row["original"] != source:
            raise ValueError("Stale original view")
        indexed[key] = row
    if indexed.keys() != expected.keys():
        raise ValueError("Incomplete position roster in " + stage)
    return indexed


def _check_notes(packet, roster, notes, metadata):
    """Cross-check the original domain pins where the optional streams exist."""
    if not isinstance(notes, dict) or not isinstance(metadata, dict):
        raise ValueError("Expected source and definition mappings")
    if not notes and not metadata:
        return
    if set(notes) != {key[2] for key in roster}:
        raise ValueError("Missing or unexpected source notes")
    questions = metadata["integrated"]["questions"]
    definitions = {}
    for domain, names in questions.items():
        if domain != "evidence":
            for name in _labels(names):
                if name in definitions:
                    raise ValueError("Ambiguous original definition")
                definitions[name] = metadata[domain]["definitions"][name]
    if definitions != packet["definitions"]:
        raise ValueError("Definitions differ from original questions")
    for key, row in roster.items():
        sources = notes[key[2]]
        integrated = sources["integrated"]
        earlier = [integrated.get(name, {}) for name in ("previous", "second12", "blind13")]
        if any(code not in CODES for tests in earlier for code in tests.values()):
            raise ValueError("Unknown earlier visual code")
        disputes = {f for tests in earlier for f, code in tests.items()
                    if f in row["tests"] and code != row["tests"][f]}
        if (_key(integrated) != key or integrated["capture_id"] != row["source"]
                or sources["evidence"]["capture_id"] != row["source"]
                or disputes != set(integrated["conflicts"]) or disputes != set(row["conflicts"])):
            raise ValueError("Source or dispute trace changed")
        for domain, names in questions.items():
            original = sources[domain]
            if (_key(original) != key or set(original["tests"]) != set(names)
                    or any(original["tests"][f] != integrated["tests"][f] for f in names)
                    or (domain != "evidence" and
                        any(original["tests"][f] != row["tests"][f] for f in names))):
                raise ValueError("Original evidence differs in " + domain)


def _prepare(packet, context):
    data, _ = normalize(packet)
    plan = normalize_plan(context["plan"], data)
    if not packet.get("definitions"):
        raise ValueError("Need each visual question's definition")
    # Reproduce both Phase 15 traces. Their totals alone cannot detect a
    # position swap, new source, edited definition or changed family screen.
    pins = dict(packet=digest(packet), plan=digest(plan), definitions_sha256=digest(packet["definitions"]),
                definitions={k: digest(v) for k, v in packet["definitions"].items()})
    for stage in ("views", "regions", "components"):
        if context[stage].get("definitions_sha256", pins["definitions_sha256"]) != pins["definitions_sha256"]:
            raise ValueError("Stale question definitions in " + stage)
    for name, module in (("evaluation", evaluation), ("families", families)):
        pins[name] = digest(context["baseline"][name])
        if pins[name] != digest(module.analyze(data, plan)):
            raise ValueError("Stale gallery " + name + " evidence, definitions or plan")
    roster = {(g["id"], r["number"], r["sha256"]): r
              for g in packet["galleries"] for r in g["rows"]}
    stages = {k: _index(context[k], roster, k) for k in _STAGES}
    notes, metadata = context.get("notes", {}), context.get("metadata", {})
    _check_notes(packet, roster, notes, metadata)
    pins.update(notes=digest(notes), metadata=digest(metadata),
                stages={k: digest(context[k]) for k in _STAGES})
    return roster, stages, plan, pins


def _parts(row):
    """Keep component indices as pointers only. A shared index cannot establish attachment."""
    parts, by_feature, gaps = [], defaultdict(list), []
    for i, part in enumerate(_list(row["components"]), 1):
        text(part["kind"])
        labels, places = _labels(part["features"]), _labels(part["regions"])
        cue = part["cue"]
        if not isinstance(cue, str):
            raise ValueError("Expected a component cue string")
        parts.append(dict(index=i, kind=part["kind"], features=labels, regions=places, cue=cue))
        if (not labels or not cue.strip() or not set(places) - {"whole", "unspecified"}
                or len(set(labels)) != len(labels) or len(set(places)) != len(places)):
            gaps.append(i)
        for f in sorted(set(labels)):
            by_feature[f].append(i)
    duplicates = defaultdict(list)
    for part in parts:
        duplicates[part["kind"], tuple(sorted(part["features"])),
                   tuple(sorted(part["regions"])), part["cue"]].append(part["index"])
    repeated = [v for v in duplicates.values() if len(v) > 1]
    return parts, by_feature, gaps, repeated


def _claim(f, raw, history, views, regional, parts, refs, relations):
    code, still = raw["tests"][f], state(raw, f)
    alternative = views["alternatives"].get(f)
    flags = []
    if f in raw["conflicts"]:
        flags.append("disputed")
    if alternative is not None and alternative != code:
        flags.append("different_view_reading")
    # Treat every differing secondary reading as a sensitivity check only.
    # Never upgrade the original view or resolve a disputed claim from it.
    sensitive = "?" if "different_view_reading" in flags else still
    issue = {"u": "unexamined", "x": "insufficient", "?": "uncertain",
             "0": "negative_audit"}.get(code)
    if issue:
        flags.append(issue)
    original, proposed = locations(raw, f), locations(regional, f)
    original -= set(regional.get("unsupported_labels", {}).get(f, []))
    associated = {z for i in refs for z in parts[i - 1]["regions"]} - {"whole", "unspecified"}
    if ((original and proposed and not original.issubset(proposed))
            or (associated and (original or proposed) and associated.isdisjoint(original | proposed))):
        flags.append("location_difference")
    if still != "1" and (refs or relations or original or proposed):
        flags.append("unresolved_link")
    if still == "1":
        if not (refs or relations):
            flags.append("no_component")
        if not (original or proposed):
            flags.append("no_region")
    prior = {name: history[name][f] for name in ("previous", "second12", "blind13")
             if f in history.get(name, {})}
    result = dict(raw=code, still=still, sensitivity=sensitive, prior=prior,
                  alternative=alternative, component_indices=refs, relation_indices=relations,
                  original_regions=list(raw["regions"].get(f, [])),
                  proposed_regions=list(regional["regions"].get(f, [])), issues=flags)
    answers = views.get("readings", {}).get(f, {}).get("answers", [])
    if answers:
        if any(a["code"] not in CODES for a in _list(answers)):
            raise ValueError("Unknown view answer code")
        result["view_answers"] = answers
        if any(a.get("withheld") for a in answers):
            flags.append("withheld_answer")
    return result


def _position(key, raw, streams, notes, features, proxies):
    gallery, number, sha = key
    components = streams["components"][key]
    parts, links, gaps, repeated = _parts(components)
    relations = _list(components["relations"])
    pair_links = defaultdict(list)
    for i, relation in enumerate(relations, 1):
        if isinstance(relation, dict):
            for f in sorted(set(_labels(relation.get("features", [])))):
                pair_links[f].append(i)
    proposals = streams["extraction"][key]["proposals"]
    views = streams["views"][key]
    alternatives = views["alternatives"]
    withheld = [dict(index=i, reasons=_labels(r["withheld"]))
                for i, r in enumerate(views.get("records", []), 1) if r.get("withheld")]
    regional = streams["regions"][key]
    regions = regional["regions"]
    for mapping in (proposals, alternatives, regions):
        if not isinstance(mapping, dict):
            raise ValueError("Expected named proposals, alternatives and regions")
        text(*mapping)
    if any(code not in CODES for code in proposals.values()):
        raise ValueError("Unknown extraction proposal code")
    if any(code not in CODES for code in alternatives.values()):
        raise ValueError("Unknown visual alternative")
    for places in regions.values():
        _labels(places)
    history = notes.get("integrated", {})
    claims = {f: _claim(f, raw, history, views, regional, parts,
                        links.get(f, []), pair_links.get(f, []))
              for f in features}
    outside = (set(alternatives) | set(regions) | set(links) | set(pair_links)) - set(features)
    missing = sorted(proxies - proposals.keys())
    issues = []
    if not parts:
        issues.append("no_components")
    if gaps or repeated:
        issues.append("component_gap")
    if not proposals or missing:
        issues.append("proxy_gap")
    if any(code not in ("0", "1") for code in proposals.values()):
        issues.append("proxy_abstention")
    if withheld:
        issues.append("withheld_view")
    if outside:
        issues.append("outside_questions")
    return dict(gallery=gallery, number=number, sha256=sha, source=raw["source"],
                source_id=notes.get("evidence", {}).get("source_id"),
                next_views=list(history.get("next_views", [])), withheld_views=withheld, claims=claims,
                components=parts, component_gaps=gaps, possible_duplicate_indices=repeated,
                relation_count=len(relations), proxies=dict(proposals), missing_proxies=missing,
                outside_questions=sorted(outside), issues=issues)


def _coverage(rows, features):
    """Conditional counts on a fixed roster. A 0 can mask a skipped pair input."""
    inputs = [[row["claims"][f] for f in features] for row in rows]
    codes = Counter(c["raw"] for cells in inputs for c in cells)
    results = dict(features=list(features), n=len(rows),
                   raw_cells={k: codes[k] for k in CODES},
                   examined_all=sum(all(c["raw"] != "u" for c in cells) for cells in inputs),
                   disputed=sum(any("disputed" in c["issues"] for c in cells) for cells in inputs),
                   with_alternative=sum(any(c["alternative"] is not None for c in cells)
                                        for cells in inputs))
    if len(features) == 1:
        positives = [cells[0] for cells in inputs if cells[0]["still"] == "1"]
        results["visible_links"] = dict(
            positives=len(positives),
            component_or_relation=sum("no_component" not in c["issues"] for c in positives),
            located=sum("no_region" not in c["issues"] for c in positives),
            both=sum("no_component" not in c["issues"] and "no_region" not in c["issues"]
                     for c in positives))
    for basis in ("raw", "still", "sensitivity"):
        positions = {"1": [], "0": [], "?": []}
        for row, cells in zip(rows, inputs):
            record = {"tests": {k: c[basis] for k, c in zip(features, cells)}}
            positions[joint(record, features)].append(row["number"])
        p, a = len(positions["1"]), len(positions["0"])
        results[basis] = dict(positions=positions, resolved=p + a, unresolved=len(rows) - p - a,
                              count_bounds=[p, len(rows) - a], resolution_share=(p + a) / len(rows))
    return results


def _queue(rows):
    batches = defaultdict(list)
    for row in rows:
        for issue in row["issues"]:
            batches[issue, row["gallery"], None].append(row["number"])
        for feature, claim in row["claims"].items():
            for issue in claim["issues"]:
                batches[issue, row["gallery"], feature].append(row["number"])
    return [dict(issue=issue, action=_ACTIONS[issue], gallery=gallery, feature=feature,
                 positions=numbers, count=len(numbers))
            for (issue, gallery, feature), numbers in
            sorted(batches.items(), key=lambda item: list(_ACTIONS).index(item[0][0]))]


def _exposure(rows, baseline, views):
    """Conservative split barriers, never inferred matches. Keep singletons."""
    by_source, by_view = defaultdict(list), defaultdict(list)
    by_hash = {r["sha256"]: (r["gallery"], r["number"]) for r in rows}
    adjacent = {}
    for row in rows:
        key = row["gallery"], row["number"]
        by_source[row["source"]].append(key)
        adjacent[key] = set()

    def connect(group):
        for k in group[1:]:
            adjacent[group[0]].add(k)
            adjacent[k].add(group[0])

    for members in by_source.values():
        connect(members)
    # Secondary capture groups constrain the split even where the actual
    # link was withheld. Retain the trace without treating it as a match.
    for key, view in views.items():
        for record in view.get("records", []):
            if "group" in record:
                by_view[record["group"]].append(key[:2])
            raw = record.get("raw", {})
            asset = raw.get("asset_sha256", raw.get("sha256"))
            if asset in by_hash:
                connect([key[:2], by_hash[asset]])
            if raw.get("capture") in by_source:
                connect([key[:2], *by_source[raw["capture"]]])
    for members in by_view.values():
        connect(members)
    galleries = []
    challenged = set()
    for trace, screen in zip(baseline["evaluation"]["galleries"], baseline["families"]["galleries"]):
        gallery = trace["id"]
        for block in trace["linked_blocks"]:
            connect([(gallery, n) for n in block])
        candidates = {}
        for kind in ("profile_repeat", "possible_variant", "partial_match"):
            pairs = screen["automatic"]["by_outcome"][kind]
            candidates[kind] = len(pairs)
            for a, b in pairs:
                connect([(gallery, a), (gallery, b)])
        challenges = []
        for name, scenario in sorted(screen["supplied_scenarios"].items()):
            for group in scenario["groups"]:
                if group["contested_positions"]:
                    challenges.append(dict(scenario=name, group=group["positions"],
                                           contested=group["contested_positions"]))
                    challenged.update((gallery, n) for n in group["contested_positions"])
        for change in screen["alternatives"]:
            challenged.update((gallery, n) for n in change["contested_positions"])
        galleries.append(dict(gallery=gallery, exposed=trace["exposed_positions"],
                              scenario_blocks=trace["linked_blocks"], candidate_pairs=candidates,
                              challenges=challenges, grouping_changes=screen["alternatives"]))
    for row in rows:
        if (row["gallery"], row["number"]) in challenged:
            row["issues"].append("family_challenge")
        if len(by_source[row["source"]]) > 1:
            row["issues"].append("reused_source")

    seen, groups = set(), []
    for start in adjacent:
        if start in seen:
            continue
        pending, members = [start], defaultdict(list)
        while pending:
            key = pending.pop()
            if key not in seen:
                seen.add(key)
                members[key[0]].append(key[1])
                pending.extend(adjacent[key] - seen)
        groups.append({k: sorted(members[k]) for k in sorted(members)})
    return dict(status="exposed", scope="Every position, source and question, including skipped cells.",
                other_history="unknown", independent_eligible=0, holdout=[], galleries=galleries,
                potential_leakage_groups=groups,
                basis="Transitive closure of repeated sources, shared view groups, scenario blocks and "
                      "candidate pairs in baseline.families. A broad screen can overgroup. "
                      "Singletons remain exposed. Unrecorded links and other sources remain open.")


def _protocol():
    """Remaining steps for a separate independent exercise, not results of this run."""
    return dict(
        independent_evaluation_run=False, independent_reference=None, measured_errors=None,
        prerequisites=[
            "Obtain permitted fresh evidence. Reconcile captures, crops, views, appearances, "
            "opportunities and order. Record prior use by feature, appearance, capture and family "
            "across chapters, exercises, drafts, reviewers and collections. Exclude unknown exposure.",
            "Before viewing results, reserve independent groups for blind testing and separate "
            "calibration. Keep linked sources, derivatives and frames together. Block related "
            "designs for unfamiliar-design tests and complete independent sequences for order.",
            "Draw representative whole looks with recorded seed and group inclusion probabilities. "
            "Report targeted challenges separately. This operator queue cannot supply the draw.",
            "Freeze evidence, definitions, rules, thresholds, units, matches, software, predictions, "
            "search history, proposals and both rankings together. Recheck pins and group leakage "
            "before reuse. Reassess affected claims after source, model or definition changes."],
        reference=[
            "Independent reviewers first inventory each whole look without hints, drafts, scores, "
            "the queue or other readings. Then independently sweep every region, side and digit, "
            "including silent regions, negatives, broader fallbacks and abstentions.",
            "Record evidence, visibility, scope, state, disagreement and time. Check attributed "
            "sources afterwards. Adjudicate against the frozen question. Preserve unresolved cases.",
            "Match each reference object once. Keep unproposed discoveries on the reference side "
            "without changing frozen predictions. Check unproposed links and wrong attachments.",
            "Count missed and withheld reference positives in recall. Missing reference rows, "
            "cells or incomplete sweeps cannot establish absence. Withhold full rates for incomplete "
            "reference scope and any empty denominator."],
        required_regions=list(ZONES),
        errors=["false detection", "missed object", "wrong type", "excessive specificity",
                "insufficient specificity", "duplicate", "wrong view association",
                "wrong attachment", "unsupported absence"],
        reporting=[
            "Break down by question, level, source, collection, visibility, scale, lighting and "
            "state. Report counts, unverifiable claims, disagreement, uncertainty, precision, "
            "recall, false absence, classification accuracy and specificity achieved.",
            "Separate evidence, inspection, resolution and automated coverage. Report D38 reasons, "
            "cases, batches and minutes for owner, annotation and audit work separately.",
            "Compare extracted and adjudicated inputs with independent reconstruction. Trace "
            "position changes even for equal totals, then counts, percentage points, rankings, "
            "relationships, group splits and merges, sequence, omitted discoveries and exceptions."],
    )


def analyze(packet, context):
    """Build a detached JSON audit with one row per original position, including all u rows."""
    try:
        roster, streams, plan, pins = _prepare(packet, context)
        features = packet["features"]
        proxies = {f for r in streams["extraction"].values() for f in r["proposals"]}
        proxies.update(context["extraction"].get("definitions", {}))
        text(*proxies)
        rows = [_position(key, raw, streams, context.get("notes", {}).get(key[2], {}),
                          features, proxies) for key, raw in roster.items()]
        exposure = _exposure(rows, context["baseline"], streams["views"])
        queue = _queue(rows)
        coverage = []
        for gallery in packet["galleries"]:
            group = [r for r in rows if r["gallery"] == gallery["id"]]
            proxy_counts = {}
            for name in sorted(proxies):
                codes = Counter(r["proxies"][name] for r in group if name in r["proxies"])
                proxy_counts[name] = dict(codes=dict(codes), missing=len(group) - sum(codes.values()))
            coverage.append(dict(gallery=gallery["id"], positions=len(group),
                                 features=[_coverage(group, [f]) for f in features],
                                 pairs=[_coverage(group, pair) for pair in plan["pairs"]],
                                 proxies=proxy_counts))
        cells = [c for r in rows for c in r["claims"].values()]
        counts = Counter(c["raw"] for c in cells)
        flags = Counter()
        for batch in queue:
            flags[batch["issue"]] += batch["count"]
        report = dict(
            version="photo-quality-v1", status="private_unreviewed_development",
            unit="numbered foreground gallery position", operator_only=True,
            pins=pins, definitions=packet["definitions"], rows=rows, coverage=coverage,
            counts=dict(positions=len(rows), claims=len(cells), raw={k: counts[k] for k in CODES},
                        unresolved=sum(c["still"] not in ("0", "1") for c in cells),
                        with_alternative=sum(c["alternative"] is not None for c in cells),
                        components=sum(len(r["components"]) for r in rows),
                        relations=sum(r["relation_count"] for r in rows),
                        queue_batches=len(queue), issues=dict(flags)),
            queue=queue, exposure=exposure, evaluation=_protocol(),
            checks=[
                "Replayed gallery evaluation and family traces. Checked all four streams against "
                "gallery, position and image hash. Source and definition pins cover supplied records.",
                "Raw preserves every still code. Still reopens disputes. Sensitivity also reopens "
                "differing alternatives. All fixed-roster bounds depend on draft labels. A scoped "
                "0 rules out co-presence even when the other cue was skipped.",
                "Queue positions refer to rows in the named gallery. Component, relation and view "
                "indices start at 1 in the corresponding input streams. "
                "Issues overlap. Batches guide evidence checks only. Defer missing evidence, "
                "escalate only consequential disputes that judgment can resolve."],
            limitations=[
                "Proxy counts are separate extraction outputs. No comparison with semantic labels.",
                "A location, component or relation proposal cannot establish coverage of a whole "
                "region, attachment, physical identity or a completed independent sweep.",
                "Raw 0 means no visible cue within scope. No absence certification. Alternative "
                "views may differ in scope, time or visibility. Disagreements are review flags.",
                "This check uses supplied identities without reading image bytes. No rights, "
                "line eligibility, runway order, independent accuracy or human effort established."])
        report["sha256"] = digest(report)
        return deepcopy(report)
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("Expected complete, joined photograph draft evidence") from exc


def _score(rows, feature, reference):
    outcomes = {k: [] for k in ("matched_positive", "matched_negative", "false_positive",
                                "contradicted_negative", "unexamined_positive", "withheld_positive",
                                "unexamined_negative", "withheld_negative", "missing_reference_row",
                                "missing_reference_cell", "unresolved_reference")}
    for row in rows:
        ref = reference.get(_key(row))
        claim = row["claims"][feature]
        code = claim["still"]
        if ref is None:
            outcome = "missing_reference_row"
        elif feature not in ref["tests"]:
            outcome = "missing_reference_cell"
        else:
            answer = state(ref, feature)
            if answer not in ("0", "1"):
                outcome = "unresolved_reference"
            elif code not in ("0", "1"):
                prefix = "unexamined" if claim["raw"] == "u" else "withheld"
                outcome = prefix + ("_positive" if answer == "1" else "_negative")
            elif answer == code:
                outcome = "matched_positive" if code == "1" else "matched_negative"
            else:
                outcome = "false_positive" if code == "1" else "contradicted_negative"
        outcomes[outcome].append(row["number"])
    counts = {k: len(v) for k, v in outcomes.items()}
    hits = counts["matched_positive"]
    rejected = counts["contradicted_negative"]
    missed = rejected + counts["unexamined_positive"] + counts["withheld_positive"]
    known = len(rows) - sum(n for k, n in counts.items() if "reference" in k)
    attempted = hits + counts["false_positive"] + counts["matched_negative"] + rejected

    def share(numerator, denominator):
        return numerator / denominator if denominator and known == len(rows) else None

    return dict(feature=feature, outcomes=outcomes, positions=len(rows), reference_resolved=known,
                jointly_resolved=attempted, known_positive_misses=missed,
                precision=share(hits, hits + counts["false_positive"]),
                recall=share(hits, hits + missed),
                false_absence=share(rejected, rejected + counts["matched_negative"]))


def rehearse(packet, context, reference):
    """Exercise fixed still-cue accounting with synthetic inputs only.

    Supply synthetic=True, quality_sha256 from analyze, and rows containing
    gallery, number, sha256, tests and optional conflicts. Missing rows and
    missing cells are distinct from supplied unresolved reference answers.
    """
    audit = analyze(packet, context)
    try:
        fields(reference, {"synthetic", "quality_sha256", "rows"})
        if reference["synthetic"] is not True or reference["quality_sha256"] != audit["sha256"]:
            raise ValueError("Expected a synthetic reference for this exact draft")
        keys = {_key(row) for row in audit["rows"]}
        index = {}
        for row in _list(reference["rows"]):
            fields(row, {"gallery", "number", "sha256", "tests"}, {"conflicts"})
            key, tests = _key(row), row["tests"]
            fields(tests, set(), packet["features"])
            disputes = _labels(row.get("conflicts", []))
            if (key not in keys or key in index or any(v not in CODES for v in tests.values())
                    or len(set(disputes)) != len(disputes) or not set(disputes) <= tests.keys()):
                raise ValueError("Unknown or duplicate reference position, question or state")
            index[key] = row
        galleries = []
        for g in packet["galleries"]:
            rows = [r for r in audit["rows"] if r["gallery"] == g["id"]]
            galleries.append(dict(gallery=g["id"], features=[
                _score(rows, f, index) for f in packet["features"]]))
        return dict(status="synthetic_rehearsal", quality_sha256=audit["sha256"],
                    reference_sha256=digest(reference), galleries=galleries,
                    scope="Fixed same-position cue questions only. No object census, independent "
                          "review or evidence of recognition performance.")
    except (KeyError, IndexError, AttributeError, TypeError) as exc:
        raise ValueError("Malformed synthetic reference") from exc
