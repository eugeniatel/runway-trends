"""D42 planning calculations for one specified question, separate from any audit.

These functions take hypothetical counts only. Confidence belongs to the named
source of variation. Neither construction addresses selection bias, reference
mistakes, missing evidence, clustering, or a search across questions.
"""

from fractions import Fraction
from math import comb, exp, expm1, fsum, log, log1p


def _check(part, whole, confidence):
    if type(part) is not int or type(whole) is not int or not 0 <= part <= whole:
        raise ValueError("Use integer counts with 0 <= part <= whole")
    if type(confidence) not in (float, int) or not 0 < confidence < 1:
        raise ValueError("Confidence must be strictly between zero and one")


def _tail(n, k, p, log_coefficient):
    """P(X >= k) for k above the mean. Terms decrease from the first mass."""
    term = exp(log_coefficient + k * log(p) + (n - k) * log1p(-p))
    yield term
    while k < n and term:
        term *= (n - k) * p / ((k + 1) * (1 - p))
        yield term
        k += 1


def _lower(x, n, confidence):
    if not n:
        return None
    if not x:
        return 0.0
    if x == n:
        return exp(log1p(-confidence) / n)
    if x == 1:
        return -expm1(log(confidence) / n)
    # Invert the exact binomial tail, using the opposite tail above the
    # mean to avoid subtracting a near-one probability. Stop at float precision.
    log_right, log_left = log(comb(n, x)), log(comb(n, x - 1))
    low, high = 0.0, 1.0
    while True:
        p = (low + high) / 2
        if p == low or p == high:
            return low
        if x > n * p:
            below = fsum(_tail(n, x, p, log_right)) < 1 - confidence
        else:
            below = fsum(_tail(n, n - x + 1, 1 - p, log_left)) > confidence
        if below:
            low = p
        else:
            high = p


def binomial_lower(successes, trials, *, confidence=0.95):
    """One-sided Clopper-Pearson limit. Zero trials yield no estimate.

    For hypothetical precision, trials count representative accepted
    positives with complete accurate references, and successes count those
    correct. Repeated views of one unit do not add trials.
    """
    _check(successes, trials, confidence)
    return dict(event_id=None, status="rehearsal", method="Clopper-Pearson",
                source_of_variation="Independent Bernoulli trials with one fixed success probability.",
                successes=successes, trials=trials, confidence=confidence,
                estimate=successes / trials if trials else None,
                lower=_lower(successes, trials, confidence),
                equation="For x > 0, solve P(X >= x | n, p_lower) = 1 - confidence.",
                limitations=["Hypothetical single question with representative, fully checked trials.",
                             "Requires a stable procedure and accurate references."])


def finite_zero_error(population, sampled, *, confidence=0.95):
    """Upper number of errors in a fixed frame given zero observed errors.

    Assume one frozen binary correctness judgment per look and a uniform
    simple random sample without replacement. Exclude E if P(0 | E) <= alpha.
    A complete census leaves no possible error under accurate review.
    """
    _check(sampled, population, confidence)
    result = dict(event_id=None, status="rehearsal", method="hypergeometric",
                  source_of_variation="Simple random sampling without replacement from one fixed frame.",
                  population=population, sampled=sampled, observed_errors=0, confidence=confidence,
                  upper_errors=None, first_ruled_out=None, p_zero_at_upper=None,
                  p_zero_at_first_ruled_out=None,
                  equation="P(0 | E) = C(population - E, sampled) / C(population, sampled)",
                  limitations=["Requires one fixed prediction per look before the draw and accurate review.",
                               "Covers this frame only. No statement about future predictions."])
    if not sampled:
        return result
    # Compare integer counts exactly, including equality at a decimal alpha.
    total = comb(population, sampled)
    cutoff = (1 - Fraction(str(confidence))) * total
    low, high = 0, population - sampled + 1
    while high - low > 1:
        mid = (low + high) // 2
        if comb(population - mid, sampled) <= cutoff:
            high = mid
        else:
            low = mid
    result.update(upper_errors=low, first_ruled_out=high,
                  p_zero_at_upper=comb(population - low, sampled) / total,
                  p_zero_at_first_ruled_out=comb(population - high, sampled) / total)
    return result
