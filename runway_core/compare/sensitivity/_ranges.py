"""D44, D64 and D68 for submitted eligibility scenarios of one question."""

from itertools import product
from math import gcd

from ...observations.storage import text

SIDES = ("left", "right")


def _tie(left, right):
    # With denominators m,n the only common shares are multiples of 1/gcd(m,n).
    # Intersect their integer numerator ranges on this common scale. An interval
    # spanning zero need not contain a possible tie (e.g. 1/2 versus 1/3 or 2/3).
    common = gcd(left["eligible"], right["eligible"])
    low, high = 0, common
    for counts in (left, right):
        step = counts["eligible"] // common
        p = counts["present"]
        low = max(low, (p + step - 1) // step)
        high = min(high, (p + counts["unresolved"]) // step)
    return low <= high


def _possibilities(left, right, contrast):
    bounds = contrast["bounds_pp"]
    if bounds is None:
        return None
    return [d for d, possible in (("lower", bounds[0] < 0), ("equal", _tie(left, right)),
                                  ("higher", bounds[1] > 0)) if possible]


def summarize(counts, selected):
    """Each ledger entry has its own denominator. Names are local to the event."""
    from ..contract import contrast, outer_limits

    chosen = {s: counts[s][selected[s]] for s in SIDES}
    pairs = []
    for a, b in product(sorted(counts["left"]), sorted(counts["right"])):
        left, right = counts["left"][a], counts["right"][b]
        result = contrast(left, right)
        pairs.append(dict(left=a, right=b, contrast=result,
                          possible_directions=_possibilities(left, right, result)))
    envelope = outer_limits(pairs)
    possibilities = None
    relation = "withheld"
    if envelope["bounds_pp"] is not None:
        possibilities = [d for d in ("lower", "equal", "higher")
                         if any(d in p["possible_directions"] for p in pairs)]
        relation = ("different" if "equal" not in possibilities else
                    "equal" if possibilities == ["equal"] else "unresolved")
    return dict(**chosen, selected=selected, contrast=contrast(chosen["left"], chosen["right"]),
                alternatives=pairs, envelope=envelope, possible_directions=possibilities,
                relation=relation)


def check_margins(margins, envelope):
    """Strict inclusion for the classification envelope only. No default cutoff."""
    fields = {"lower_pp", "upper_pp", "justification", "predeclared"}
    if not isinstance(margins, dict) or set(margins) != fields or margins["predeclared"] is not True:
        raise ValueError("Supply justified, predeclared lower_pp and upper_pp margins")
    text(margins["justification"])
    lower, upper = margins["lower_pp"], margins["upper_pp"]
    if (any(type(x) not in (int, float) for x in (lower, upper))
            or not -100 <= lower < 0 < upper <= 100):
        raise ValueError("Use percentage point margins straddling zero within the prevalence scale")
    bounds = envelope["bounds_pp"]
    if bounds is None:
        result = "withheld"
    elif lower < bounds[0] and bounds[1] < upper:
        result = "inside"
    elif bounds[1] < lower or bounds[0] > upper:
        result = "outside"
    else:
        result = "touches_or_crosses"
    return dict(margins=margins, classification_envelope=result,
                scope="Only the submitted eligibility and missing classification ranges. "
                      "Predeclaration and justification are supplied assumptions. Precision is unverified.")
