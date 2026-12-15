"""D44, D63–68, D151 and D167–174 for fixed, unreviewed gallery positions.

Every question uses the same eligible positions, including unexamined ones.
All sensitivity checks reopen disputes unless explicitly marked as recorded.
"""

from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor
from typing import Union

from .common import joint


@dataclass(frozen=True)
class _Tally:
    """Position counts or exact sums of within-group shares."""

    n: int
    present: Union[int, Fraction]
    absent: Union[int, Fraction]

    def __sub__(self, other):
        return _Tally(self.n - other.n, self.present - other.present, self.absent - other.absent)

    def weighted(self, weight=1):
        scale = Fraction(weight, self.n)
        return _Tally(weight, scale * self.present, scale * self.absent)

    def bounds(self):
        if not self.n:
            return None
        return Fraction(self.present, self.n), 1 - Fraction(self.absent, self.n)

    def rates(self):
        bounds = self.bounds()
        resolved = self.present + self.absent
        return dict(bounds=list(map(float, bounds)) if bounds else None,
                    coverage=float(resolved / self.n) if self.n else None,
                    resolved_share=float(self.present / resolved) if resolved else None)

    def counts(self):
        return dict(eligible=self.n, present=self.present, absent=self.absent,
                    unresolved=self.n - self.present - self.absent, **self.rates())


def _total(parts):
    n = p = a = 0
    for part in parts:
        n += part.n
        p += part.present
        a += part.absent
    return _Tally(n, p, a)


def _count(codes, positions):
    values = [codes[i] for i in positions]
    return _Tally(len(values), values.count("1"), values.count("0"))


def _contrast(tallies, reference=None):
    """Use the Phase 8 right-minus-left convention, including for fractional weights."""
    if len(tallies) != 2 or any(not tally.n for tally in tallies.values()):
        return None
    left, right = (t.bounds() for t in tallies.values())
    lo, hi = 100 * (right[0] - left[1]), 100 * (right[1] - left[0])
    direction = ("higher" if lo > 0 else "lower" if hi < 0 else
                 "equal" if lo == hi == 0 else "unresolved")
    result = dict(bounds_pp=[float(lo), float(hi)], direction=direction,
                  difference_pp=float(lo) if lo == hi else None)
    if reference and reference["direction"] in ("higher", "lower"):
        result["reversal"] = direction in ("lower", "higher") and direction != reference["direction"]
        result["reversal_possible"] = lo < 0 if reference["direction"] == "higher" else hi > 0
    return result


def _positions(tallies, reference=None):
    return dict(rates={g: t.counts() for g, t in tallies.items()},
                contrast=_contrast(tallies, reference))


def _partition(numbers, families):
    """Intersect with the cohort before allocating one vote to each retained group."""
    eligible = set(numbers)
    groups = []
    for family in families:
        members = sorted(eligible.intersection(family))
        if members:
            groups.append(members)
    grouped = {i for group in groups for i in group}
    groups.extend([i] for i in numbers if i not in grouped)
    return sorted(groups)


def _thirds(size):
    # Match the structure analysis. Empty bins stay visible but cannot be omitted.
    split = [0, (size + 1) // 3, (2 * size + 1) // 3, size]
    return [list(range(a + 1, b + 1)) for a, b in zip(split, split[1:])]


def _concentration(parts, present):
    """How much of the observed support is confined to a single group?"""
    peak = max((part.present for part in parts), default=0)
    return dict(groups=sum(map(len, parts.values())),
                groups_with_support=sum(len(groups) for t, groups in parts.items() if t.present),
                largest_share_of_present=peak / present if present else None,
                leading_groups=[members for t, groups in parts.items() if t.present == peak
                                for members in groups] if present else [])


def _directions(omissions, key):
    """Count the actual omission trials, including undefined comparisons."""
    outcomes = Counter()
    for trials in omissions.values():
        for trial in trials:
            result = trial[key]
            direction = result["direction"] if result else "undefined"
            outcomes[direction] += len(trial["omit_one_of"])
    return dict(outcomes)


def _sensitivity(codes, tallies, partition, *, equal_weight=False):
    """Leave one block out on one side at a time, never aligning groups by index.

    Blocks with identical counts yield identical results. Keep their identities
    together and calculate each distinct omission only once.
    """
    parts = {}
    for g, groups in partition.items():
        by_count = {}
        for members in groups:
            by_count.setdefault(_count(codes[g], members), []).append(members)
        parts[g] = by_count
    reference = _contrast(tallies)
    result = dict(concentration={}, omissions={})
    if equal_weight:
        weighted = {g: _total(t.weighted(len(groups)) for t, groups in by_count.items())
                    for g, by_count in parts.items()}
        result.update(rates={g: dict(groups=t.n, **t.rates()) for g, t in weighted.items()},
                      contrast=_contrast(weighted, reference))
    for g, by_count in parts.items():
        result["concentration"][g] = _concentration(by_count, tallies[g].present)
        trials = []
        for removed, members in by_count.items():
            remaining = tallies[g] - removed
            trial = dict(omit_one_of=members, removed=removed.counts(), remaining=remaining.counts(),
                         contrast=_contrast({**tallies, g: remaining}, reference))
            if equal_weight:
                kept = weighted[g] - removed.weighted()
                trial.update(equal_group_rates=dict(groups=kept.n, **kept.rates()),
                             equal_group_contrast=_contrast({**weighted, g: kept}, result["contrast"]))
            trials.append(trial)
        result["omissions"][g] = trials
    if len(tallies) == 2:
        result["omission_directions"] = _directions(result["omissions"], "contrast")
        if equal_weight:
            result["equal_group_omission_directions"] = _directions(
                result["omissions"], "equal_group_contrast")
    return result


def _examples(numbers, limit):
    """Space examples along the gallery. No random draw or inference."""
    if len(numbers) <= limit:
        return numbers
    if limit == 1:
        return [numbers[len(numbers) // 2]]
    return [numbers[i * (len(numbers) - 1) // (limit - 1)] for i in range(limit)]


def _challenge(tallies, codes, members, contrast, limit):
    """How many resolved position-level answers would have to change?

    First put all unknowns at their most adverse endpoints. Each changed
    answer can then move the difference by at most 1/min(n). The smaller
    gallery alone has enough resolved answers to reach or pass equality.
    An exact tie needs one more change on either side to reverse direction.
    """
    if not contrast or contrast["direction"] not in ("higher", "lower"):
        return None
    left, right = tallies
    high, low = (right, left) if contrast["direction"] == "higher" else (left, right)
    gap = tallies[high].bounds()[0] - tallies[low].bounds()[1]
    changes = gap * min(t.n for t in tallies.values())
    exceptions = {}
    for g, code in ((high, "0"), (low, "1")):
        positions = [i for i in members[g] if codes[g][i] == code]
        exceptions[g] = dict(code=code, count=len(positions), examples=_examples(positions, limit))
    return dict(min_changes_to_erase=ceil(changes), min_changes_to_allow_reversal=floor(changes) + 1,
                exceptions=exceptions)


def _cohort(codes, raw, members, partitions, limit, reference=None):
    def counts(values):
        return {g: _count(values[g], ids) for g, ids in members.items()}

    tallies = counts(codes)
    result = _positions(tallies, reference)
    result["as_recorded"] = _positions(counts(raw), result["contrast"])
    result["challenge"] = _challenge(tallies, codes, members, result["contrast"], limit)
    result["positions"] = _sensitivity(codes, tallies, partitions["positions"])
    result["thirds"] = _sensitivity(codes, tallies, partitions["thirds"])
    result["families"] = {
        name: _sensitivity(codes, tallies, groups, equal_weight=True)
        for name, groups in partitions["families"].items()
    }
    return result


def _standardize(strata, reference):
    """Use pooled position counts as the common target distribution (D66)."""
    galleries = list(next(iter(strata.values())))
    if len(galleries) != 2:
        return None
    pooled = {label: sum(t.n for t in sides.values()) for label, sides in strata.items()}
    missing = {g: [label for label, sides in strata.items() if not sides[g].n] for g in galleries}

    def target(labels):
        total = sum(pooled[k] for k in labels)
        weights = {k: pooled[k] / total for k in labels}
        eligible = {g: sum(strata[k][g].n for k in labels) for g in galleries}
        result = dict(weights=weights, eligible=eligible, rates=None, contrast=None)
        if labels and all(strata[k][g].n for k in labels for g in galleries):
            mixed = {g: _total(strata[k][g].weighted(pooled[k]) for k in labels) for g in galleries}
            result.update(rates={g: t.rates() for g, t in mixed.items()},
                          contrast=_contrast(mixed, reference))
        return result

    result = target(list(strata))
    if any(missing.values()):
        shared = [k for k in strata if all(strata[k][g].n for g in galleries)]
        result.update(missing=missing, common_support=target(shared))
    return result


def _trace(rows, features, codes, raw):
    """Reasons may overlap. A negative can settle a pair despite a disputed partner."""
    trace = dict(present=[], absent=[], unresolved=[], disputed=[], reopened=[],
                 competing=[], insufficient=[], unexamined=[])
    for row in rows:
        i = row["number"]
        code = codes[i]
        if any(f in row["conflicts"] for f in features):
            trace["disputed"].append(i)
        if code in ("0", "1"):
            trace["present" if code == "1" else "absent"].append(i)
            continue
        trace["unresolved"].append(i)
        if raw[i] in ("0", "1"):
            trace["reopened"].append(i)
        readings = {row["tests"][f] for f in features}
        for value, reason in (("?", "competing"), ("x", "insufficient"), ("u", "unexamined")):
            if value in readings:
                trace[reason].append(i)
    return trace


def _partitions(members, thirds, families):
    def groups(scenario):
        return {g: _partition(ids, scenario.get(g, [])) for g, ids in members.items()}

    return dict(positions=groups({}), thirds=groups(thirds),
                families={k: groups(v) for k, v in sorted(families.items())})


def _inputs(data, plan):
    galleries = {g["id"]: g["rows"] for g in data["galleries"]}
    features = data["features"]
    known = set(features)
    if (len(galleries) not in (1, 2) or len(galleries) != len(data["galleries"])
            or any(not isinstance(g, str) or not g for g in galleries)):
        raise ValueError("Expected one or two distinct galleries")
    if (len(features) < 2 or len(known) != len(features)
            or any(not isinstance(f, str) or not f or "+" in f for f in features)
            or not isinstance(plan["subset"], str) or not plan["subset"]
            or type(plan["limit"]) is not int or plan["limit"] < 1):
        raise ValueError("Expected normalized feature names, subset and limit")
    for rows in galleries.values():
        if not rows:
            raise ValueError("Expected at least one position per gallery")
        for i, row in enumerate(rows, 1):
            if (type(row["number"]) is not int or row["number"] != i
                    or not isinstance(row["lower"], str) or not row["lower"]
                    or set(row["tests"]) != known or not set(row["conflicts"]) <= known
                    or any(v not in ("1", "0", "?", "x", "u") for v in row["tests"].values())):
                raise ValueError("Expected a stratum and complete readings for every position")
    for name, scenario in plan["families"].items():
        if not isinstance(name, str) or not name:
            raise ValueError("Expected named family scenarios")
        for g, groups in scenario.items():
            numbers = [i for group in groups for i in group]
            if (g not in galleries or len(set(numbers)) != len(numbers) or any(len(v) < 2 for v in groups)
                    or any(type(i) is not int or not 1 <= i <= len(galleries[g]) for i in numbers)):
                raise ValueError("Expected disjoint groups of valid positions")
    seen = set()
    for pair in plan["pairs"]:
        if (not isinstance(pair, list) or len(pair) != 2 or len(set(pair)) != 2
                or not set(pair) <= known or tuple(pair) in seen):
            raise ValueError("Expected unique ordered pairs of distinct known features")
        seen.add(tuple(pair))
    return galleries, [[f] for f in features] + plan["pairs"]


def analyze(data, plan):
    """Analyze normalized galleries and a validated plan, preserving declared order."""
    try:
        galleries, queries = _inputs(data, plan)
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("Expected normalized gallery data and comparison plan") from exc

    def members(label=None):
        return {g: [r["number"] for r in rows if label is None or r["lower"] == label]
                for g, rows in galleries.items()}

    all_ids, subset = members(), members(plan["subset"])
    strata = {k: members(k) for k in sorted({r["lower"] for rows in galleries.values() for r in rows})}
    thirds = {g: _thirds(len(rows)) for g, rows in galleries.items()}
    full_groups = _partitions(all_ids, thirds, plan["families"])
    subset_groups = _partitions(subset, thirds, plan["families"])
    questions = {}
    for question in queries:
        codes = {g: {r["number"]: joint(r, question) for r in rows} for g, rows in galleries.items()}
        raw = {g: {r["number"]: joint(r, question, disputed=False) for r in rows}
               for g, rows in galleries.items()}
        trace = {g: _trace(rows, question, codes[g], raw[g]) for g, rows in galleries.items()}
        full = _cohort(codes, raw, all_ids, full_groups, plan["limit"])
        reference = full["contrast"]
        by_label = {k: {g: _count(codes[g], ids) for g, ids in positions.items()}
                    for k, positions in strata.items()}
        questions["+".join(question)] = dict(
            features=list(question), trace=trace, all=full,
            subset=_cohort(codes, raw, subset, subset_groups, plan["limit"], reference),
            strata={k: _positions(t, reference) for k, t in by_label.items()},
            standardized=_standardize(by_label, reference))
    return dict(
        status="exploratory_unreviewed", unit="Numbered foreground gallery position",
        gallery_order=list(galleries), subset=plan["subset"], strata=strata, thirds=thirds,
        questions=questions,
        method=dict(
            joint="Pairs require both cues at this position.",
            scope="Observed galleries only. Lower labels describe form. Line eligibility is unknown.",
            ranges="Shares from 0 to 1. Unknowns include disputes unless using as_recorded. "
                   "Reason lists can overlap. Classification bounds omit errors and missing positions.",
            contrast="Second minus first in percentage points. No sampling test or stability margin.",
            mix="Pooled position weights by lower label. A missing stratum blocks the full adjustment.",
            families="Equal mean of within-group shares including singletons, conditional on each "
                     "plan partition. These hypotheses do not establish design identity.",
            omissions="One nonempty group per trial on one side. Thirds use the nearest positions "
                      "in original gallery order. Subsets retain original numbers.",
            reversal="Opposite strict direction versus all for subset, strata and mix, versus the "
                     "cohort for raw and family rates, versus the uncut rate for each omission. "
                     "Reversal possible includes unresolved ranges reaching the opposite sign.",
            challenge="Minimum position-level answer changes to lose or reverse the strict direction "
                      "after assigning unknowns against it. Examples span gallery order. "
                      "These checks do not measure error."))
