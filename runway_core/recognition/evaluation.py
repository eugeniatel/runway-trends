"""Operator diagnostics for two exposed streams of machine readings (D38, D41–44).

The raw gallery v1 packet fixes the roster. A mapping pairs questions for
inspection without asserting identical definitions. No image access, threshold
selection, adjudication or independent evaluation occurs here.
"""

from collections import Counter, defaultdict
import math
import re

__all__ = ["analyze", "threshold_diagnostics"]

_CODES = ("1", "0", "?", "x", "u")
_RESOLVED = ("1", "0")
_PRIOR = _CODES + ("disputed",)
_MODEL = _CODES + ("missing_row", "missing_test")
_CUTS = (0.0, 0.25, 0.5, 0.75, 1.0)

# One primary route per open or opposing pair. The trace retains both states.
_ACTIONS = {
    "opposite": "Check both definitions, exclusions and visibility for the negative reading.",
    "missing_row": "Check the position and model run for omitted output.",
    "missing_test": "Check the feature roster and the omitted test.",
    "disputed": "Revisit the earlier conflicting readings and preserve unresolved alternatives.",
    "unexamined": "Inspect the skipped question even if the other stream supplied a code.",
    "ambiguous": "Check the competing explanations against the visible cue and its scope.",
    "insufficient": "Defer until the missing detail is visible in permitted evidence.",
}


def _text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected nonempty text")
    return value


def _list(value):
    if not isinstance(value, list):
        raise ValueError("Expected a list")
    return value


def _names(value):
    names = {_text(name) for name in _list(value)}
    if len(names) != len(value):
        raise ValueError("Duplicate feature")
    return names


def _dict(value):
    if not isinstance(value, dict):
        raise ValueError("Expected a dictionary")
    for key in value:
        _text(key)
    return value


def _tests(row):
    tests = _dict(row.get("tests"))
    if any(code not in _CODES for code in tests.values()):
        raise ValueError("Invalid test code")
    return tests


def _key(gallery, row):
    number = row.get("number")
    sha = _text(row.get("sha256"))
    if type(number) is not int or number < 1 or not re.fullmatch("[0-9a-f]{64}", sha):
        raise ValueError("Expected positive integer position and lowercase image SHA-256")
    return _text(gallery), number, sha


def _roster(reference, mapping):
    version = _dict(reference).get("version")
    if type(version) is not int or version != 1:
        raise ValueError("Expected a raw gallery v1 packet")
    features = _names(reference.get("features"))
    definitions = _dict(reference.get("definitions"))
    if not features or definitions.keys() != features:
        raise ValueError("Supply the definition of every prior feature")
    for definition in definitions.values():
        _text(definition)
    if not _dict(mapping) or any(_text(f) not in features for f in mapping.values()):
        raise ValueError("Map model features to declared prior questions")

    galleries = _list(reference.get("galleries"))
    if len(galleries) not in (1, 2):
        raise ValueError("Expected one or two galleries")
    roster, names, images = {}, set(), set()
    for group in galleries:
        gallery = _text(_dict(group).get("id"))
        rows = _list(group.get("rows"))
        if gallery in names or not rows:
            raise ValueError("Duplicate or empty reference gallery")
        names.add(gallery)
        for i, row in enumerate(rows, 1):
            key = _key(gallery, _dict(row))
            if key[1] != i or key[2] in images:
                raise ValueError("Expected consecutive reference positions with unique images")
            images.add(key[2])
            if (_tests(row).keys() != features
                    or not _names(row.get("conflicts", [])) <= features):
                raise ValueError("Inconsistent prior tests or conflicts")
            roster[key] = row
    return roster


def _check_score(score):
    if score is not None and (type(score) not in (float, int) or not 0 <= score <= 1):
        raise ValueError("Expected a finite score from 0 to 1 or None")


def _predictions(rows, roster):
    index = {}
    for row in _list(rows):
        key = _key(_dict(row).get("gallery"), row)
        if key not in roster or key in index:
            raise ValueError("Duplicate position or mismatched gallery, position or image")
        scores = _dict(row.get("scores"))
        if _tests(row).keys() != scores.keys():
            raise ValueError("Supply a score or explicit None for each model test")
        for score in scores.values():
            _check_score(score)
        index[key] = row
    return index


def _share(n, total):
    return n / total if total else None


def threshold_diagnostics(scores):
    """Describe a score stream on a fixed grid without any reference labels.

    Each cut is inclusive. Missing scores stay outside the scored denominator.
    No cut assigns a test code. In particular, a low score cannot supply a 0.
    """
    values = []
    for score in _list(scores):
        _check_score(score)
        if score is not None:
            values.append(score)
    n = len(values)
    return dict(n=len(scores), scored=n, unscored=len(scores) - n,
                minimum=min(values, default=None), maximum=max(values, default=None),
                mean=_share(math.fsum(values), n),
                at_or_above=[dict(threshold=t, count=sum(v >= t for v in values))
                             for t in _CUTS])


def _issue(model, prior):
    if model in _RESOLVED and prior in _RESOLVED:
        return "opposite" if model != prior else None
    if model in ("missing_row", "missing_test"):
        return model
    if prior == "disputed":
        return "disputed"
    if "u" in (model, prior):
        return "unexamined"
    return "ambiguous" if "?" in (model, prior) else "insufficient"


def _position(key, prior, prediction, mapping):
    gallery, number, sha = key
    claims = {}
    for feature, question in mapping.items():
        raw = prior["tests"][question]
        state = "disputed" if question in prior.get("conflicts", []) else raw
        if prediction is None:
            code, score = "missing_row", None
        else:
            code = prediction["tests"].get(feature, "missing_test")
            score = prediction["scores"].get(feature)
        claims[feature] = dict(model=code, score=score, prior_raw=raw, prior=state,
                               issue=_issue(code, state))
    return dict(gallery=gallery, number=number, sha256=sha, claims=claims)


def _coverage(codes, states):
    counts = Counter(codes)
    n = len(codes)
    p, a = counts["1"], counts["0"]
    return dict(counts={s: counts[s] for s in states}, resolved=p + a, unresolved=n - p - a,
                resolution_share=_share(p + a, n), count_bounds=[p, n - a],
                share_bounds=[_share(p, n), _share(n - a, n)],
                positive_share_among_resolved=_share(p, p + a))


def _summary(cells):
    table = {m: dict.fromkeys(_PRIOR, 0) for m in _MODEL}
    scores = defaultdict(list)
    for c in cells:
        table[c["model"]][c["prior"]] += 1
        scores[c["model"]].append(c["score"])
    raw = Counter(c["prior_raw"] for c in cells)
    model = _coverage([c["model"] for c in cells], _MODEL)
    prior = _coverage([c["prior"] for c in cells], _PRIOR)
    prior["raw_counts"] = {s: raw[s] for s in _CODES}
    model["examined"] = sum(model["counts"][s] for s in ("1", "0", "?", "x"))
    prior["examined"] = len(cells) - raw["u"]
    opposite = table["1"]["0"] + table["0"]["1"]
    joint = table["1"]["1"] + table["0"]["0"] + opposite
    return dict(n=len(cells), model=model, prior=prior, model_by_prior=table,
                jointly_resolved=joint, opposites=opposite,
                opposite_share_among_jointly_resolved=_share(opposite, joint),
                prior_positive_without_model_positive=prior["counts"]["1"] - table["1"]["1"],
                model_positive_without_prior_positive=model["counts"]["1"] - table["1"]["1"],
                scores=threshold_diagnostics([c["score"] for c in cells]),
                scores_by_model_code={k: threshold_diagnostics(scores[k]) for k in _CODES})


def _summaries(rows, mapping):
    return {f: _summary([r["claims"][f] for r in rows]) for f in mapping}


def _queue(rows):
    batches = defaultdict(list)
    for row in rows:
        for feature, claim in row["claims"].items():
            issue = claim["issue"]
            if issue:
                batches[issue, row["gallery"], feature].append(row["number"])
    rank = {issue: i for i, issue in enumerate(_ACTIONS, 1)}
    order = sorted(batches, key=lambda k: (rank[k[0]], -len(batches[k]), k[1], k[2]))
    return [dict(priority=rank[issue], issue=issue, action=_ACTIONS[issue],
                 gallery=g, feature=f, count=len(batches[issue, g, f]), positions=batches[issue, g, f])
            for issue, g, f in order]


def analyze(rows, reference, mapping):
    """Compare mapped cues by exact (gallery, position, image SHA-256).

    The model can omit rows or tests. Its test and score keys must match.
    The prior must cover the entire numbered roster. Each mapping key defines
    an expected model test, even if absent throughout. Distinct cues can map
    to the same prior question and are always reported separately.
    """
    roster = _roster(reference, mapping)
    index = _predictions(rows, roster)
    mapping = dict(sorted(mapping.items()))
    questions = sorted(set(mapping.values()))
    observed = {f for r in rows for f in r["tests"]}
    trace = [_position(k, prior, index.get(k), mapping) for k, prior in roster.items()]
    groups = defaultdict(list)
    for row in trace:
        groups[row["gallery"]].append(row)
    return dict(
        version="recognition-evaluation-v1", status="private_unreviewed_development",
        operator_only=True, unit="numbered foreground gallery position",
        positions=len(trace), supplied_rows=len(index), mapping=mapping,
        prior_definitions={f: reference["definitions"][f] for f in questions},
        unmapped_model=sorted(observed - mapping.keys()),
        unmapped_prior=sorted(set(reference["features"]) - set(questions)),
        missing_throughout=sorted(mapping.keys() - observed),
        exposure=dict(status="exposed", positions=len(trace), independent_eligible=0,
                      holdout=[], independent_evaluation_run=False, calibration_fitted=False,
                      scope="All supplied positions, images and questions including omissions. "
                            "Other exposure and related designs remain unverified."),
        pooled=_summaries(trace, mapping),
        galleries={g: _summaries(group, mapping) for g, group in groups.items()},
        rows=trace, queue=_queue(trace),
        interpretation=[
            "Compare mapped questions only. Definitions can differ. Codes describe two machine "
            "readings. A model 0 concerns only its scoped signal. Neither stream adjudicates the other.",
            "Each position counts once per feature, including omissions. Bounds vary only open "
            "states. Prior disputes reopen even matching raw codes. Examined uses original codes.",
            "Fixed inclusive cuts describe score counts among scored cells. Scores express signal "
            "strength only. No probability estimate, changed code or acceptance threshold follows.",
            "Queue one primary reason per open or opposing pair, then larger batches within each "
            "priority. Inspect the full trace for overlapping gaps. Keep this queue out of blind review.",
            "Independent testing needs fresh permitted evidence, separate calibration groups, "
            "linked views and related designs kept together, frozen rules and blind inventories "
            "covering agreements, omissions, negatives and unproposed features."])
