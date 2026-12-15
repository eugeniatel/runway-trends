"""Operator preparation for D42 and D174–180 on unreviewed gallery drafts.

Keep the manifest with the full, rechecked operator draft and software revision.
Source references and any supplied definitions are bound by the outer draft.
A digest cannot establish chronology, unseen evidence or reviewer independence.
Keep these predictions away from blind reviewers.

    freeze = analyze(data, plan)
    check = compare(data, plan, {
        "synthetic": True, "freeze_sha256": freeze["sha256"],
        "rows": [{"gallery": "g", "number": 1, "tests": {"a": "1", "b": "u"}}],
    })

The optional rehearsal takes separate synthetic readings for all features at
each supplied position. Missing positions stay on the roster. Both calls use
the same normalized data and plan as the other gallery analyses.
"""

from copy import deepcopy
from hashlib import sha256
import json

from .common import joint, state

__all__ = ["analyze", "compare"]

_CODES = ("1", "0", "?", "x", "u")


def _digest(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         sort_keys=True, separators=(",", ":"))
    return sha256(encoded.encode("utf-8")).hexdigest()


def _share(count, total):
    return count / total if total else None


def _blocks(gallery, families):
    """Close links across scenarios for leakage control only (D174)."""
    neighbors = {}
    for scenario in families.values():
        for group in scenario.get(gallery, []):
            first = group[0]
            for other in group[1:]:
                neighbors.setdefault(first, set()).add(other)
                neighbors.setdefault(other, set()).add(first)
    blocks = []
    seen = set()
    for start in sorted(neighbors):
        if start in seen:
            continue
        pending = [start]
        members = []
        while pending:
            number = pending.pop()
            if number not in seen:
                seen.add(number)
                members.append(number)
                pending.extend(neighbors[number] - seen)
        blocks.append(sorted(members))
    return blocks


def _check_tests(tests, features):
    if (not isinstance(tests, dict) or set(tests) != set(features)
            or any(code not in _CODES for code in tests.values())):
        raise ValueError("Supply one explicit gallery code per declared feature")


def _prediction(rows, features):
    """A decisive zero can resolve a pair even when one cue was skipped."""
    positions = {"1": [], "0": [], "?": []}
    gaps = dict(unexamined=[], insufficient=[], competing=[], disputed=[])
    fully_resolved = 0
    for row in rows:
        number = row["number"]
        positions[joint(row, features)].append(number)
        raw = {row["tests"][f] for f in features}
        for code, reason in (("u", "unexamined"), ("x", "insufficient"), ("?", "competing")):
            if code in raw:
                gaps[reason].append(number)
        if any(f in row["conflicts"] for f in features):
            gaps["disputed"].append(number)
        elif raw <= {"1", "0"}:
            fully_resolved += 1
    n = len(rows)
    resolved = n - len(positions["?"])
    return dict(features=list(features), positions=positions, input_gaps=gaps,
                coverage=dict(eligible=n, examined_all=n - len(gaps["unexamined"]),
                              resolved_all=fully_resolved, resolved=resolved,
                              resolution_share=_share(resolved, n)))


def _gallery(gallery, features, plan):
    name, rows = gallery["id"], gallery["rows"]
    numbers = [row["number"] for row in rows]
    if not numbers or any(type(n) is not int or n != i for i, n in enumerate(numbers, 1)):
        raise ValueError("Need the full numbered gallery roster")
    for row in rows:
        _check_tests(row["tests"], features)
    hypotheses = []
    for pair in plan["pairs"]:
        prediction = _prediction(rows, pair)
        # Conditioning on a visible first cue is a separate, directional
        # question. Do not count an unknown first cue as a negative.
        first = [r["number"] for r in rows if state(r, pair[0]) == "1"]
        unknown = set(prediction["positions"]["?"])
        answered = sum(i not in unknown for i in first)
        prediction["given_first_visible"] = dict(
            positions=first, second_resolved=answered,
            resolution_share=_share(answered, len(first)))
        hypotheses.append(prediction)
    return dict(id=name, exposed_positions=numbers,
                linked_blocks=_blocks(name, plan["families"]),
                features=[_prediction(rows, [f]) for f in features],
                hypotheses=hypotheses)


def analyze(data, plan):
    """Pin every planned pair, including unresolved and unsuccessful cases."""
    try:
        galleries = [_gallery(g, data["features"], plan) for g in data["galleries"]]
        if not galleries or len({g["id"] for g in galleries}) != len(galleries):
            raise ValueError("Need distinct galleries")
        manifest = dict(
            version=1, status="unreviewed_development", data_sha256=_digest(data),
            unit="numbered_foreground_gallery_position", plan=deepcopy(plan),
            eligibility="All supplied positions per gallery. Line and appearance identity unverified.",
            rule="Both cues visible at one position. Reopen disputes. A visible negative rules "
                 "out the conjunction. Input gaps can overlap. Pair order sets the conditioning cue.",
            exposure=dict(status="exposed", independent_eligible=0, other_history="unverified",
                          scope="All supplied positions and features, including unexamined cues",
                          linked_blocks="Keep overlapping scenarios together within each gallery. "
                                        "Neither family identity nor independence is established."),
            galleries=galleries,
            required_for_independent_evaluation=dict(
                evidence="Obtain permitted, unexposed evidence and reconcile captures, appearances, "
                         "eligibility and order. Audit prior use across features and sources.",
                groups="Keep views, derivatives and related designs together across sources. "
                       "Reserve complete independent sequences for sequence claims.",
                sampling="Sample whole looks representatively. Separate targeted challenges.",
                protocol="Fix definitions, matching, alternatives and decision criteria. Preserve "
                         "evidence, software, search history, predictions, proposals and separate "
                         "synthesis and investigation rankings before review.",
                reference="Blind independent inventories must include negatives, skipped regions, "
                          "missed objects and unproposed links. Record disagreements, adjudication, "
                          "uncertainty and review effort.",
                reconstruction="Independently check observations, relationships, counts, family "
                               "splits and mergers, sequences, missed findings and synthesis. "
                               "Reassess dependent claims after revisions."))
        manifest["sha256"] = _digest(manifest)
        return manifest
    except (KeyError, TypeError, IndexError, AttributeError) as exc:
        raise ValueError("Expected normalized gallery data and plan") from exc


def _references(freeze, features, reference):
    if (not isinstance(reference, dict) or set(reference) != {"synthetic", "freeze_sha256", "rows"}
            or reference["synthetic"] is not True or reference["freeze_sha256"] != freeze["sha256"]
            or not isinstance(reference["rows"], list)):
        raise ValueError("Supply synthetic reference rows bound to this gallery freeze")
    sizes = {g["id"]: len(g["exposed_positions"]) for g in freeze["galleries"]}
    index = {name: {} for name in sizes}
    for row in reference["rows"]:
        if not isinstance(row, dict) or set(row) != {"gallery", "number", "tests"}:
            raise ValueError("Expected gallery, number and reference tests")
        name, number = row["gallery"], row["number"]
        if (not isinstance(name, str) or name not in sizes or type(number) is not int
                or not 1 <= number <= sizes[name] or number in index[name]):
            raise ValueError("Duplicate or out-of-scope reference position")
        _check_tests(row["tests"], features)
        index[name][number] = dict(row, conflicts=[])
    return index


def _by_number(prediction):
    return {i: code for code, numbers in prediction["positions"].items() for i in numbers}


def _discrepancies(prediction, rows):
    """Compare by identity, retaining omissions even when net counts match."""
    features = prediction["features"]
    reference = _prediction(rows, features)
    proposed, supplied = _by_number(prediction), _by_number(reference)
    skipped = set(prediction["input_gaps"]["unexamined"])
    outcomes = dict(matched_positive=[], matched_negative=[], false_positive=[],
                    contradicted_negative=[], unexamined_positive=[], withheld_positive=[],
                    unexamined_negative=[], withheld_negative=[], missing_reference=[],
                    unresolved_reference=[])
    for number, draft in sorted(proposed.items()):
        ref = supplied.get(number)
        if ref is None:
            outcome = "missing_reference"
        elif ref == "?":
            outcome = "unresolved_reference"
        elif draft == "?":
            prefix = "unexamined" if number in skipped else "withheld"
            outcome = prefix + ("_positive" if ref == "1" else "_negative")
        elif draft == ref:
            outcome = "matched_positive" if ref == "1" else "matched_negative"
        else:
            outcome = "false_positive" if draft == "1" else "contradicted_negative"
        outcomes[outcome].append(number)

    counts = {k: len(v) for k, v in outcomes.items()}
    eligible = len(proposed)
    known = reference["coverage"]["resolved"]
    errors = counts["false_positive"] + counts["contradicted_negative"]
    measured = counts["matched_positive"] + counts["matched_negative"] + errors
    hits = counts["matched_positive"]
    positives = len(reference["positions"]["1"])
    delta = counts["false_positive"] - counts["contradicted_negative"]
    return dict(features=list(features), outcomes=outcomes, eligible=eligible,
                reference_input_gaps=reference["input_gaps"],
                reference_resolved=known, jointly_resolved=measured,
                error_coverage=_share(measured, eligible), errors=errors,
                disagreement_among_resolved=_share(errors, measured),
                known_positive_misses=positives - hits, known_reference_positives=positives,
                recall=_share(hits, positives) if known == eligible else None,
                precision=_share(hits, hits + counts["false_positive"]) if known == eligible else None,
                draft_minus_reference_count=delta if measured == eligible else None)


def compare(data, plan, reference):
    """Reproduce the freeze before a synthetic, position-level discrepancy check."""
    freeze = analyze(data, plan)
    index = _references(freeze, data["features"], reference)
    galleries = []
    for gallery in freeze["galleries"]:
        name = gallery["id"]
        numbers = sorted(index[name])
        rows = [index[name][i] for i in numbers]
        galleries.append(dict(id=name, supplied_positions=numbers,
                              features=[_discrepancies(p, rows) for p in gallery["features"]],
                              hypotheses=[_discrepancies(p, rows) for p in gallery["hypotheses"]]))
    return dict(status="synthetic_rehearsal", freeze_sha256=freeze["sha256"],
                reference_sha256=_digest(reference), galleries=galleries,
                scope="Same-position cue and conjunction discrepancies only. Precision and recall "
                      "require a fully resolved reference. Object omissions, relationships, reviewer "
                      "independence and real-world performance remain unverified.")
