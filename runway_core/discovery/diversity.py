"""D163–D168. Distributions over supported category–appearance incidences."""

from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import comb, exp, fsum, log

from .evidence import coverage, label, names


def _metrics(mass):
    total = sum(mass.values())
    if not total:
        return None
    p = {k: Fraction(m, total) for k, m in sorted(mass.items()) if m}
    largest = max(p.values())
    simpson = sum(v ** 2 for v in p.values())
    return dict(shares={k: float(v) for k, v in p.items()},
                leaders=[k for k, v in p.items() if v == largest], largest_share=float(largest),
                richness=len(p), shannon_effective=exp(-fsum(v * log(v) for v in p.values())),
                simpson_concentration=float(simpson), inverse_simpson=float(1 / simpson))


def _weights(positive, looks, allocation):
    mass = Counter()
    for look in looks:
        traits = positive[look]
        if traits:
            weight = Fraction(1, len(traits)) if allocation == "equal_look" else 1
            for trait in traits:
                mass[trait] += weight
    return mass


def distribution(positive, looks, allocation):
    """Empty or unresolved-only looks carry no mass. Keep their IDs in coverage."""
    mass = _weights(positive, looks, allocation)
    return dict(allocation=allocation, looks=list(looks),
                contributors=[look for look in looks if positive[look]],
                occurrences=sum(len(positive[k]) for k in looks),
                mass={k: float(v) for k, v in sorted(mass.items())},
                total_mass=int(sum(mass.values())), metrics=_metrics(mass))


def _leader_bounds(matrix, positive, allocation):
    """Outer bounds, conditional on this roster. Each look is allocated jointly.

    For a confirmed category its smallest equal-look weight occurs when
    every unresolved category is present. For one unresolved category its
    largest weight occurs when it alone is added to the confirmed set.
    """
    lower, upper = Counter(), Counter()
    split = allocation == "equal_look"
    for look, traits in positive.items():
        possible = {t for t, col in matrix.items() if col[look].status == "unresolved"}
        for t in traits:
            lower[t] += Fraction(1, len(traits) + len(possible)) if split else 1
            upper[t] += Fraction(1, len(traits)) if split else 1
        for t in possible:
            upper[t] += Fraction(1, len(traits) + 1) if split else 1
    bounds = {t: [float(lower[t]), float(upper[t])] for t in matrix}
    robust = [t for t in matrix if lower[t] and all(lower[t] > upper[x] for x in matrix if x != t)]
    return dict(mass_bounds=bounds, strict_leader=robust[0] if robust else None,
                scope="Unnormalized mass. Shared constraints may narrow the bounds.")


def _difference(first, second):
    if not first["eligible"] or not second["eligible"]:
        return None

    def endpoints(row):
        return (Fraction(100 * row["present"], row["eligible"]),
                Fraction(100 * (row["eligible"] - row["absent"]), row["eligible"]))

    low_a, high_a = endpoints(first)
    low_b, high_b = endpoints(second)
    return low_b - high_a, high_b - low_a


def _stability(local, settings):
    """D68 descriptive containment only. No model for measurement error."""
    a, b, trait = (settings[k] for k in ("first", "second", "category"))
    delta = _difference(local[a]["coverage"][trait], local[b]["coverage"][trait])
    verdict = None
    if delta:
        low, high = (Fraction(str(x)) for x in settings["bounds_pp"])
        if low <= delta[0] and delta[1] <= high:
            verdict = "inside_declared_limits"
        elif delta[0] > high or delta[1] < low:
            verdict = "outside_declared_limits"
        else:
            verdict = "unresolved"
    return dict(settings=settings, change_pp=list(map(float, delta)) if delta else None,
                containment=verdict, inference=None,
                limit="Second minus first in percentage points. Missing classifications only. "
                      "The proposed limits, measurement precision and timing are unverified.")


def _richness_sample(positive, looks, effort):
    """Uniform subsets without replacement from fully comparable looks only."""
    n, k = len(looks), effort["looks"]
    if n < k:
        return dict(available=n, subsets=0, expected=None, range=None, reason="Too few complete looks.")
    total = comb(n, k)
    counts = Counter(trait for look in looks for trait in positive[look])
    expected = sum(1 - Fraction(comb(n - count, k), total) for count in counts.values())
    result = dict(available=n, subsets=total, expected=float(expected), range=None)
    if total > effort["max_subsets"]:
        result["reason"] = "Range withheld because exact enumeration exceeds the declared budget."
    else:
        sizes = Counter(len(set().union(*(positive[i] for i in subset)))
                        for subset in combinations(looks, k))
        result.update(range=[min(sizes), max(sizes)],
                      histogram={str(k): v for k, v in sorted(sizes.items())})
    return result


def _equal_groups(positive, groups, allocation):
    # Each occupied group contributes one normalized distribution. An overlap
    # contributes to each local estimate but only once to the pooled union.
    combined = Counter()
    empty = []
    for key, looks in groups.items():
        weights = _weights(positive, looks, allocation)
        total = sum(weights.values())
        if total:
            for name, mass in weights.items():
                combined[name] += Fraction(mass, total)
        else:
            empty.append(key)
    return dict(empty=empty, contributing_groups=len(groups) - len(empty), metrics=_metrics(combined))


def _group_summary(matrix, positive, groups, allocation, complete, effort):
    local = {}
    incidence = Counter()
    presence = {}
    for name, looks in groups.items():
        incidence.update(looks)
        observed = [k for k in looks if k in complete]
        row = local[name] = distribution(positive, looks, allocation)
        row["coverage"] = {trait: coverage({k: col[k] for k in looks}) for trait, col in matrix.items()}
        row["complete_only"] = distribution(positive, observed, allocation)
        if effort:
            row["matched_effort"] = _richness_sample(positive, observed, effort)
        for trait in row["mass"]:
            presence.setdefault(trait, []).append(name)
    members = sorted(incidence)
    contrasts = []
    for a, b in combinations(groups, 2):
        left, right = local[a]["metrics"], local[b]["metrics"]
        x, y = set(local[a]["mass"]), set(local[b]["mass"])
        changes = None
        if left and right:
            changes = {t: right["shares"].get(t, 0) - left["shares"].get(t, 0) for t in sorted(x | y)}
        differences = {}
        for t in matrix:
            delta = _difference(local[a]["coverage"][t], local[b]["coverage"][t])
            differences[t] = list(map(float, delta)) if delta else None
        contrasts.append(dict(first=a, second=b, common_looks=sorted(set(groups[a]) & set(groups[b])),
                              observed_both=sorted(x & y), observed_only_first=sorted(x - y),
                              observed_only_second=sorted(y - x), share_change=changes,
                              look_prevalence_change_pp=differences))
    return dict(local=local, observed_in=presence, contrasts=contrasts,
                pooled_union=distribution(positive, members, allocation),
                equal_group=_equal_groups(positive, groups, allocation),
                equal_look=distribution(positive, members, "equal_look"),
                outside_groups=sorted(positive.keys() - incidence.keys()),
                overlapping_looks=sorted(k for k, n in incidence.items() if n > 1))


def _contributions(positive, matrix, order):
    counts = Counter(trait for traits in positive.values() for trait in traits)
    result = {}
    for look, traits in positive.items():
        result[look] = dict(observed=sorted(traits),
                            lost_if_removed=sorted(t for t in traits if counts[t] == 1),
                            recurrence_lost_if_removed=sorted(t for t in traits if counts[t] == 2),
                            also_observed_elsewhere=sorted(t for t in traits if counts[t] > 1))
    if order:
        seen, uncertain = set(), set()
        for index, look in enumerate(order, 1):
            new = positive[look] - seen
            result[look].update(position=index, first_observed=sorted(new),
                                possible_earlier=sorted(new & uncertain),
                                previously_observed=sorted(positive[look] & seen))
            seen.update(positive[look])
            uncertain.update(t for t, col in matrix.items() if col[look].status == "unresolved")
    return result


def _similarity(matrix, looks, traits):
    pairs = []
    for first, second in combinations(looks, 2):
        common = [t for t in traits if matrix[t][first].resolved and matrix[t][second].resolved]
        excluded = [t for t in traits if "not_applicable" in (matrix[t][first].status, matrix[t][second].status)]
        adequate = [t for t in common if matrix[t][first].adequate and matrix[t][second].adequate]
        a = {t for t in common if matrix[t][first].status == "present"}
        b = {t for t in common if matrix[t][second].status == "present"}
        score = len(a & b) / len(a | b) if a or b else None
        pairs.append(dict(looks=[first, second], assessed=common, intended=len(traits),
                          excluded=excluded, adequate=adequate,
                          unresolved=sorted(set(traits) - set(common) - set(excluded)),
                          shared_positive=sorted(a & b), shared_negative=sorted(set(common) - a - b),
                          only_first=sorted(a - b), only_second=sorted(b - a),
                          union=len(a | b), jaccard=score,
                          rankable=score is not None and len(common) == len(traits)))
    ranked = [p for p in pairs if p["rankable"]]
    assessed = [p for p in ranked if len(p["adequate"]) == len(traits)]
    best = max((p["jaccard"] for p in ranked), default=None)
    matched = max((p["jaccard"] for p in assessed), default=None)
    return dict(traits=traits, pairs=pairs, maximum=best,
                closest=[p["looks"] for p in ranked if p["jaccard"] == best],
                adequate_closest=[p["looks"] for p in assessed if p["jaccard"] == matched])


def groups(value, population):
    if not isinstance(value, dict):
        raise ValueError("Expected named groups of appearances")
    return {label(k): sorted(names(v, population, empty=True)) for k, v in sorted(value.items())}


def describe(matrix, population, spec, order):
    allocation = spec["allocation"]
    positive = {k: {t for t, col in matrix.items() if col[k].status == "present"} for k in population}
    complete = [k for k in population if all(col[k].resolved for col in matrix.values())]
    undisputed = [k for k in population if not any(col[k].disputed for col in matrix.values())]
    adequate = [k for k in complete if all(col[k].adequate for col in matrix.values())]
    eligible = [k for k in population if any(col[k].status != "not_applicable" for col in matrix.values())]
    incomplete = [k for k in eligible if any(col[k].status == "unresolved" for col in matrix.values())]
    cov = {trait: coverage(column) for trait, column in matrix.items()}
    supported = distribution(positive, population, allocation)
    other = "equal_look" if allocation == "occurrence" else "occurrence"
    result = dict(coverage=cov, eligible=eligible, complete=complete, unresolved=incomplete,
                  excluded=sorted(set(population) - set(eligible)),
                  resolved_empty=[k for k in complete if not positive[k]],
                  observed_richness=len(supported["mass"]) if any(v["resolved"] for v in cov.values()) else None,
                  ambiguity=_leader_bounds(matrix, positive, allocation) if eligible else None,
                  possible_additions=[t for t, v in cov.items() if v["unresolved"] and not v["support"]],
                  distribution=supported, alternative_weighting=distribution(positive, population, other),
                  complete_only=distribution(positive, complete, allocation),
                  adequate_complete_only=distribution(positive, adequate, allocation),
                  undisputed_only=distribution(positive, undisputed, allocation),
                  contributions=_contributions(positive, matrix, order))
    dims = spec.get("dimensions", {})
    result["similarity"] = {label(d): _similarity(matrix, population, names(traits, matrix))
                            for d, traits in sorted(dims.items())}
    effort = spec.get("effort")
    if "groups" in spec:
        result["groups"] = _group_summary(matrix, positive, groups(spec["groups"], population),
                                          allocation, complete, effort)
        if "stability" in spec:
            result["stability"] = _stability(result["groups"]["local"], spec["stability"])
    if "families" in spec:
        families = groups(spec["families"], population)
        family = _group_summary(matrix, positive, families, allocation, complete, None)
        family["omit_repeated_family"] = {
            f: distribution(positive, sorted(positive.keys() - set(ids)), allocation)
            for f, ids in families.items() if len(ids) > 1}
        result["families"] = family
        if "groups" in spec:
            result["family_by_group"] = {
                f: {g: sorted(set(ids) & set(row["looks"])) for g, row in result["groups"]["local"].items()}
                for f, ids in families.items()}
    return result
