"""D54, D59–D61, D72, D76. Work from matched, ordered landmarks only.

Frame ticks are on the supplied presentation timeline. No timing is inferred
from file order or a guessed frame rate. Each sample pins a scope as in
measure(), a cycle identifier, edit at entry, and three marks: edge, origin
and reference. The nonrotating local reference is a horizontal span at the
target's depth. For paired edges use image order on the requested axis.
Identity, stability and comparability checks are supplied judgments.
"""

from copy import deepcopy
from fractions import Fraction
from itertools import groupby

from ..observations.storage import text
from .measurements import (LIMITS, _points, check_scope, choice, fields,
                           flag, invalid, number)

_TARGET = ("event_id", "appearance_id", "subject_id", "entity_id", "layer", "region", "side", "scale")
_CAMERA = ("source_id", "camera_id", "orientation", "mirrored")
_EDITS = {"continuous", "cut", "gap", "repeat", "slow_motion", "replay", "edited", "unknown"}


def _values(points, axis):
    i = "xy".index(axis)
    # Form differences in the supplied decimal coordinates before converting
    # to binary floats. Subtracting separately rounded positions can turn a
    # pure translation into a spurious change of width.
    def coordinate(point, index):
        return Fraction(str(point[index]))

    left, right = points["reference"]
    scale = coordinate(right, 0) - coordinate(left, 0)
    origin = coordinate(points["origin"][0], i)
    offsets = [coordinate(pt, i) - origin for pt in points["edge"]]
    result = dict(position=float(offsets[0] / scale))
    if len(offsets) == 2:
        first, second = offsets
        if first >= second:
            raise ValueError("Reversed or coincident paired boundaries")
        result.update(second=float(second / scale), span=float((second - first) / scale),
                      center=float((second + first) / (2 * scale)))
    if "companion" in points:
        other = coordinate(points["companion"][0], i) - origin
        result.update(companion=float(other / scale), offset=float((offsets[0] - other) / scale))
    return result


def _frame(sample, axis, paired, companion):
    fields(sample, ("scope", "tick", "edit", "cycle", "marks", "stable_reference"),
           ("alternatives",))
    text(sample["cycle"])
    if type(sample["tick"]) is not int or sample["tick"] < 0:
        raise ValueError("Expected nonnegative integer timeline ticks")
    edit = choice(sample["edit"], _EDITS)
    scope, marks = sample["scope"], sample["marks"]
    errors = check_scope(scope)
    if scope["orientation"] == "oblique":
        errors.append("oblique view not supported for tracking")
    if edit in ("repeat", "slow_motion", "replay", "edited", "unknown"):
        errors.append(edit)
    if not flag(sample["stable_reference"]):
        errors.append("unstable local reference")
    required = {"edge": 2 if paired else 1, "origin": 1, "reference": 2}
    if companion:
        required["companion"] = 1
    fields(marks, (), required)
    raw, ids = {}, {}
    for role, count in required.items():
        if role not in marks:
            errors.append("missing " + role)
            continue
        m = marks[role]
        fields(m, ("entity_id", "layer", "edge_id", "visibility", "points"))
        text(m["entity_id"], m["layer"], m["edge_id"])
        if role == "edge" and (m["entity_id"] != scope["entity_id"] or m["layer"] != scope["layer"]):
            errors.append("different edge owner")
        if choice(m["visibility"], {"clear"} | LIMITS) != "clear":
            errors.append(role + " " + m["visibility"])
        ids[role] = (m["entity_id"], m["layer"], m["edge_id"])
        raw[role] = m["points"]
        errors.extend(_points(scope, role, m["points"], count))
    if len(set(ids.values())) != len(ids):
        errors.append("target and reference landmarks must be distinct")
    placements = [raw]
    alternatives = sample.get("alternatives", {})
    if not isinstance(alternatives, dict):
        raise ValueError("Expected named joint placements")
    for label, updates in alternatives.items():
        text(label)
        fields(updates, (), marks)
        if not updates:
            raise ValueError("Supply changed coordinates")
        for role, points in updates.items():
            errors.extend(_points(scope, role, points, required[role]))
        placements.append({**raw, **updates})
    frame = dict(tick=sample["tick"], phase=scope["phase"], cycle=sample["cycle"],
                 state_id=scope["state_id"], reasons=errors)
    if not errors:
        try:
            values = [_values(p, axis) for p in placements]
            frame["nominal"] = values[0]
            frame["ranges"] = {key: [min(v[key] for v in values), max(v[key] for v in values)]
                               for key in values[0]}
        except (ValueError, OverflowError) as exc:
            errors.append(str(exc))
    return frame, ids


def _difference(first, last, key):
    lo, hi = first["ranges"][key]
    low, high = last["ranges"][key]
    lower, upper = number(low - hi), number(high - lo)
    direction = ("increasing" if lower > 0 else "decreasing" if upper < 0 else
                 "equal_samples" if lower == upper == 0 else "unresolved")
    return dict(delta=last["nominal"][key] - first["nominal"][key],
                placement_range=[lower, upper], direction=direction)


def _cycle_data(frames, phases, keys):
    complete, incomplete = [], []
    patterns = {k: [] for k in keys}
    seen = set()
    for cycle, group in groupby(frames, key=lambda f: f["cycle"]):
        if cycle in seen:
            raise ValueError("Cycle labels must be contiguous")
        seen.add(cycle)
        samples = list(group)
        observed = [s["phase"] for s in samples]
        if observed != phases:
            incomplete.append(dict(cycle=cycle, observed=observed,
                                   missing=[p for p in phases if p not in observed]))
            continue
        complete.append(cycle)
        for key in keys:
            pattern = [_difference(a, b, key)["direction"] for a, b in zip(samples, samples[1:])]
            if "unresolved" not in pattern and {"increasing", "decreasing"}.intersection(pattern):
                patterns[key].append(pattern)
    repeated = {k: [p for i, p in enumerate(patterns[k]) if p not in patterns[k][:i]
                    and p in patterns[k][i+1:]] for k in keys}
    return dict(complete=complete, incomplete=incomplete, recurring_phase_patterns=repeated)


def _segment(frames, seconds, phases):
    first, last = frames[0], frames[-1]
    duration = number((last["tick"] - first["tick"]) * seconds) if seconds is not None else None
    metrics = {}
    for key in first["nominal"]:
        values = [f["nominal"][key] for f in frames]
        low = [f["ranges"][key][0] for f in frames]
        high = [f["ranges"][key][1] for f in frames]
        steps = [_difference(a, b, key) for a, b in zip(frames, frames[1:])]
        for step, a, b in zip(steps, frames, frames[1:]):
            step.update(start_tick=a["tick"], end_tick=b["tick"])
            if seconds is not None:
                step["per_second"] = number(step["delta"] / ((b["tick"] - a["tick"]) * seconds))
        matched, previous = [], {}
        for f in frames:
            phase = f["phase"]
            if phase in previous and previous[phase]["cycle"] != f["cycle"]:
                a = previous[phase]
                matched.append(dict(phase=phase, start_tick=a["tick"], end_tick=f["tick"],
                                    **_difference(a, f, key)))
            previous[phase] = f
        net = _difference(first, last, key)
        metrics[key] = dict(steps=steps, matched_phase_changes=matched, net=net,
                            excursion=number(max(values) - min(values)),
                            excursion_bounds=[max(0, max(low) - min(high)), number(max(high) - min(low))],
                            exact_sample_return=net["direction"] == "equal_samples" and max(low) > min(high))
    return dict(start_tick=first["tick"], end_tick=last["tick"], state_id=first["state_id"],
                duration_s=duration, sample_count=len(frames), metrics=metrics,
                cycles=_cycle_data(frames, phases, metrics) if phases is not None else None)


def track(samples, *, axis, paired=False, companion=False, phases=None, time_base=None):
    """Local projected displacements in reference spans, segmented at each break.

    With companion=True, supply a tracked point on another named edge for
    signed first-edge minus companion offsets, even if their order reverses.
    Specify the ordered list of sampled phases per cycle to check recurrence.
    Use 'time_base' with positive seconds_per_tick, playback_rate and a verified
    flag for physical timing. A missing or unverified clock permits amplitudes
    only. A rate other than 1 is excluded from real-time calculations. One
    changing span alone establishes neither deformation nor reconfiguration.
    """
    choice(axis, {"x", "y"})
    flag(paired)
    flag(companion)
    if not isinstance(samples, list):
        raise ValueError("Expected a sequence of matched samples")
    if phases is not None:
        if not isinstance(phases, list) or len(phases) < 2:
            raise ValueError("Declare two or more ordered phases")
        text(*phases)
        if len(set(phases)) != len(phases):
            raise ValueError("Use unique phase labels within one cycle")
    seconds = None
    if time_base is not None:
        fields(time_base, ("verified", "seconds_per_tick", "playback_rate"))
        rate = number(time_base["playback_rate"], positive=True)
        tick_duration = number(time_base["seconds_per_tick"], positive=True)
        if flag(time_base["verified"]) and rate == 1:
            seconds = tick_duration
    frames, segments, breaks, run = [], [], [], []
    seen = set()
    first_ids = None
    for i, sample in enumerate(samples):
        frame, ids = _frame(sample, axis, paired, companion)
        scope = sample["scope"]
        if any(scope[k] != samples[0]["scope"][k] for k in _TARGET):
            raise ValueError("Separate tracks for different participants, regions or sides")
        if i and samples[i-1]["tick"] >= sample["tick"]:
            raise ValueError("Timeline ticks must increase strictly")
        if first_ids is None and not frame["reasons"]:
            first_ids = ids
        if first_ids is not None and first_ids != ids:
            frame["reasons"].append("changed edge or reference identity")
        image = (scope["source_id"], scope["frame"])
        if image in seen:
            frame["reasons"].append("repeated source frame")
        seen.add(image)
        frames.append(frame)
        causes = list(frame["reasons"])
        if i:
            previous = samples[i-1]["scope"]
            if sample["edit"] in ("cut", "gap"):
                causes.append(sample["edit"])
            if any(scope[k] != previous[k] for k in _CAMERA):
                causes.append("different camera or orientation")
            if scope["state_id"] != previous["state_id"]:
                causes.append("different configuration")
        if causes:
            breaks.append(dict(index=i, reasons=causes))
            if len(run) > 1:
                segments.append(_segment(run, seconds, phases))
            run = []
        if not frame["reasons"]:
            run.append(frame)
    if len(run) > 1:
        segments.append(_segment(run, seconds, phases))
    return dict(valid=bool(segments), samples=deepcopy(samples), frames=frames,
                segments=segments, breaks=breaks, axis=axis, paired=paired, companion=companion,
                unit="local reference spans", phases=deepcopy(phases), time_base=deepcopy(time_base),
                timing_limitation=None if seconds is not None else "verified real-time clock required",
                reasons=[] if segments else ["no comparable continuous pair"])


def reconfiguration(samples, *, axis, operation, effect, alternative, retained,
                    transition_seen, held_after, paired=False):
    """Test one proposed change using before, transition, after and follow-up.

    A held new state in a comparable phase must be explicitly observed.
    No duration threshold or inference from a new coordinate. Supply one
    sample for each of those four roles. For a longer sequence select the
    landmarks only after inspecting continuity throughout the interval.
    """
    text(operation, effect, alternative, retained)
    flag(transition_seen)
    flag(held_after)
    reading = track(samples, axis=axis, paired=paired)
    if len(samples) != 4:
        return invalid(["require before, transition, after and follow-up"], track=reading)
    before, transition, after, check = [s["scope"] for s in samples]
    errors = [cause for b in reading["breaks"] for cause in b["reasons"]
              if cause != "different configuration"]
    if not transition_seen:
        errors.append("operation not observed")
    if not held_after or check["state_id"] != after["state_id"]:
        errors.append("new arrangement not shown to persist")
    if before["state_id"] == after["state_id"]:
        errors.append("no distinct resulting configuration")
    if before["phase"] != check["phase"]:
        errors.append("no comparable follow-up phase")
    if errors:
        return invalid(errors, track=reading)
    return dict(valid=True, reasons=[], payload=dict(
        reference=before["state_id"], transition=transition["state_id"], after=after["state_id"],
        change=operation, effect=effect, alternative=alternative, retained=retained,
        track=reading, transition_seen=transition_seen, held_after=held_after,
        scope="observed interval only"))
