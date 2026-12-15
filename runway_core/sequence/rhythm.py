"""D154–D156 and D161. All coordinates count positions in one intact span."""

from collections import Counter
from decimal import Decimal
from itertools import groupby

from .readings import ABSENT, EXCLUDED, MISSING, PRESENT, RESOLVED, UNKNOWN


def ratio(p, n):
    return p / n if n else None


def counts(states):
    c = Counter(states)
    p, a = c[PRESENT], c[ABSENT]
    u = sum(c[s] for s in UNKNOWN)
    n = p + a + u
    return dict(present=p, absent=a, unresolved=u, eligible=n, excluded=c[EXCLUDED],
                missing_positions=c[MISSING], minimum=ratio(p, n), maximum=ratio(p + u, n),
                resolved_share=ratio(p, p + a), coverage=ratio(p + a, n))


def concentration(states, first, last):
    inside = counts(states[first-1:last])
    outside = counts(states[:first-1] + states[last:])
    delta = None
    if inside["eligible"] and outside["eligible"]:
        delta = [inside["minimum"] - outside["maximum"], inside["maximum"] - outside["minimum"]]
    total = inside["present"] + outside["present"]
    return dict(interval=[first, last], inside=inside, outside=outside,
                inside_minus_outside_limits=delta, known_occurrences=total,
                fraction_of_known_occurrences=ratio(inside["present"], total))


def _longest(states, allowed):
    return max((len(list(items)) for included, items in groupby(states, allowed) if included),
               default=0)


def _gap(positions, states, i, j):
    between = states[i+1:j]
    observed = all(s == ABSENT for s in between)
    known = _longest(between, lambda s: s == ABSENT)
    possible = _longest(between, lambda s: s != EXCLUDED)
    return dict(start=i+1, end=j+1, earlier=positions[i], later=positions[j],
                distance=j-i, intervening=j-i-1, appearances=positions[i+1:j], states=between,
                longest_absence_limits=[known, possible],
                kind=("adjacent" if not between else "return" if observed else "separated_sightings"))


def rhythm(positions, states, intervals):
    indices = [i for i, state in enumerate(states) if state == PRESENT]
    runs = []
    for _, items in groupby(enumerate(indices), lambda pair: pair[1] - pair[0]):
        block = [index for _, index in items]
        i, j = block[0], block[-1]
        left = states[i-1] if i else "span_start"
        right = states[j+1] if j+1 < len(states) else "span_end"
        runs.append(dict(start=i+1, end=j+1, length=len(block), appearances=positions[i:j+1],
                         left=left, right=right, open_left=left != ABSENT, open_right=right != ABSENT))
    spacing = [_gap(positions, states, i, j) for i, j in zip(indices, indices[1:])]
    intervals = [concentration(states, start, end) for start, end in intervals]
    return dict(counts=counts(states), occurrences=[i+1 for i in indices], runs=runs,
                spacing=spacing, returns=[gap for gap in spacing if gap["kind"] == "return"],
                concentrations=intervals)


def transition(source, destination, a, b, lag):
    """Keep fixed offsets. A missing intermediate never shortens the lag."""
    pairs, excluded, missing = [], [], []
    for i in range(len(a)-lag):
        pair = [i+1, i+1+lag]
        x, y = a[i], b[i+lag]
        if MISSING in (x, y):
            missing.append(pair)
        elif EXCLUDED in (x, y):
            excluded.append(pair)
        else:
            pairs.append((pair, x, y))
    hits = [pair for pair, x, y in pairs if x == y == PRESENT]
    ruled_out = [pair for pair, x, y in pairs if ABSENT in (x, y)]
    unknown = [pair for pair, x, y in pairs
               if ABSENT not in (x, y) and (x in UNKNOWN or y in UNKNOWN)]
    starts = sum(x == PRESENT for _, x, y in pairs)
    possible_starts = sum(x in UNKNOWN for _, x, y in pairs)
    known_destinations = sum(x == PRESENT and y in RESOLVED for _, x, y in pairs)
    exact = not possible_starts and known_destinations == starts and not missing
    complete = bool(pairs) and not unknown and not missing
    return dict(source=source, destination=destination, lag=lag, eligible=len(pairs),
                hits=hits, count=len(hits) if complete else None, supported_count=len(hits),
                ruled_out=ruled_out, unresolved=unknown,
                excluded=excluded, missing=missing, known_starts=starts, unresolved_starts=possible_starts,
                resolved_destinations=known_destinations,
                terminal_positions=list(range(max(1, len(a)-lag+1), len(a)+1)),
                share=ratio(len(hits), len(pairs)) if complete else None,
                resolved_share=ratio(len(hits), len(hits)+len(ruled_out)),
                conditional=ratio(len(hits), starts) if exact else None,
                conditional_among_resolved=ratio(len(hits), known_destinations))


def progression(points):
    """Compare decimal readings as recorded, retaining all intervening evidence."""
    steps, reversals, plateaus = [], [], []
    previous = None
    for i, (a, b) in enumerate(zip(points, points[1:]), 1):
        if a is None or b is None:
            direction = None
            previous = None
        else:
            x, y = Decimal(a), Decimal(b)
            direction = "increase" if y > x else "decrease" if y < x else "plateau"
            if direction == "plateau":
                plateaus.append([i, i+1])
            else:
                if previous and direction != previous:
                    reversals.append([i, i+1])
                previous = direction
        steps.append(dict(start=i, end=i+1, direction=direction))
    direction = None
    if len(points) >= 3 and None not in points:
        direction = "mixed" if reversals else previous or "constant"
    # Preserve spans of sustained movement and pauses or reversals followed
    # by resumption. A missing endpoint breaks the chain of comparisons.
    movements, resumptions = [], []
    for sign, group in groupby(steps, lambda step: step["direction"]):
        block = list(group)
        movements.append(dict(start=block[0]["start"], end=block[-1]["end"], direction=sign))
    for left, middle, right in zip(movements, movements[1:], movements[2:]):
        if (left["direction"] in ("increase", "decrease") and middle["direction"]
                and left["direction"] == right["direction"]):
            resumptions.append(dict(direction=left["direction"], interruption=middle,
                                    resumed_at=right["start"]))
    return dict(values=points, steps=steps, reversals=reversals, plateaus=plateaus,
                movements=movements, resumptions=resumptions,
                direction=direction, measured=sum(x is not None for x in points))
