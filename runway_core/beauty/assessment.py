"""Deterministic draft answers. See examples() for the visual input format."""

from datetime import date

from ..observations.storage import dump, text
from .rules import CLAIMS, FEATURES, TESTS


OBSCURED = ("occluded", "out_of_frame", "insufficient_resolution",
            "motion_obscured", "lighting_obscured")
DESCRIPTORS = ("silhouette", "material_appearance", "extent", "joins", "behavior", "composition")


def _check_fields(obj, allowed, required=()):
    if not isinstance(obj, dict) or set(obj) - set(allowed) or set(required) - set(obj):
        raise ValueError(f"Expected fields {sorted(allowed)}, including {sorted(required)}")


def _report(feature_id, cues):
    """The reported reading never substitutes for an inspection or widens the claim."""
    fields = ("source_id", "locator", "date", "statement", "scope", "kind")
    _check_fields(cues, fields + ("explicit_exclusion",), fields)
    text(*cues.values())
    if date.fromisoformat(cues["date"]).isoformat() != cues["date"]:
        raise ValueError("Use a calendar date in YYYY-MM-DD form")
    if cues["scope"] not in ("entity", "appearance"):
        raise ValueError("Keep collection reports in observations.add_claim at collection scope")
    if cues["kind"] != CLAIMS[feature_id][0]:
        raise ValueError("The attributed proposition must match this question")
    citation = (f"Reported {cues['kind']} at {cues['scope']} scope by "
                f"{cues['source_id']}, {cues['date']}, {cues['locator']}.")
    limit = "Source attribution only. No visual observation follows."
    if "explicit_exclusion" in cues:
        if cues["explicit_exclusion"] != cues["statement"]:
            raise ValueError("Preserve the exact scoped exclusion in the source assertion")
        return dict(status="absent", reason=citation, negative_coverage=cues["explicit_exclusion"],
                    uncertainty=limit)
    return dict(status="present", value=cues["statement"], reason=citation, uncertainty=limit)


def assess(feature_id, cues):
    """Return only observations.record answer fields for one scoped question.

    The caller supplies entity, region, side, state, view and revision pins
    separately. 'observed' lists literal cues from TESTS. A 'note' preserves
    a broader observation. 'limitation' on usable evidence withholds resolution.
    Only inspected, clear counterevidence with negative_coverage can exclude.
    A failed localization goes in 'unexamined' with a limitation. For conflicting
    views Phase 3 additionally requires distinct support and challenge captures.
    On the claim path the supplied kind is a manual mapping of an affirmative
    statement. For an explicit denial also supply the statement in
    explicit_exclusion. No inference is made from source silence.
    """
    text(feature_id)
    if feature_id not in FEATURES or not isinstance(cues, dict):
        raise ValueError("Expected a known beauty question and an object of cues")
    if not cues:
        return dict(status="not_examined", reason="No inspection supplied for this question.")
    if feature_id in CLAIMS:
        return _report(feature_id, cues)
    test = TESTS[feature_id]
    visible = cues.get("visibility")
    text(visible)
    limitation = cues.get("limitation")
    if visible not in ("clear", "partial"):
        _check_fields(cues, ("visibility", "limitation"))
        text(limitation)
        if visible in OBSCURED:
            return dict(status="not_observable", reason=visible.replace("_", " "), missing=limitation)
        if visible in ("unexamined", "not_applicable", "conflicting"):
            status = "not_examined" if visible == "unexamined" else visible
            return dict(status=status, reason=limitation)
        raise ValueError("Unknown visibility")

    allowed = {"visibility", "observed", "note", "limitation", "negative_coverage"}
    if feature_id == "beauty_experimental":
        allowed.add("descriptors")
    _check_fields(cues, allowed)
    for key in ("note", "limitation", "negative_coverage"):
        if key in cues:
            text(cues[key])
    observed = cues.get("observed", [])
    if not isinstance(observed, list):
        raise ValueError("Use a list of observed cues")
    text(*observed)
    context, positive = test.context.split(), test.positive.split()
    seen = set(observed)
    if len(seen) != len(observed) or seen - {*context, *positive, test.negative}:
        raise ValueError(f"Duplicate or unrelated cue for {feature_id}")
    if test.negative in seen and seen.intersection(positive):
        raise ValueError("Resolve incompatible cues or retain separate conflicting sources")
    if "negative_coverage" in cues and test.negative not in seen:
        raise ValueError("Coverage alone is not counterevidence")
    if "descriptors" in cues:
        _check_fields(cues["descriptors"], DESCRIPTORS, DESCRIPTORS)
        text(*(v for v in cues["descriptors"].values() if v is not None))
    reason = ", ".join(key.replace("_", " ") for key in sorted(seen))
    reason = " / ".join(filter(None, (reason, cues.get("note")))) or "No decisive cue recorded."
    negative = test.negative in seen
    missing = [key.replace("_", " ") for key in context + ([] if negative else positive)
               if key not in seen]
    if negative and "negative_coverage" not in cues:
        missing.append("complete inspected coverage")
    if feature_id == "beauty_experimental" and not negative:
        if not cues.get("note") or not cues.get("descriptors", {}).get("extent"):
            missing.append("reason and localized descriptors")
        else:
            reason += " / " + dump(cues["descriptors"])
    if visible == "partial" or limitation or missing:
        return dict(status="indeterminate", reason=reason, alternatives=[test.alternative],
                    missing=limitation or ", ".join(missing) or "Clear evidence of the whole cue",
                    uncertainty=FEATURES[feature_id]["fallback"])
    if negative:
        return dict(status="absent", reason=reason, negative_coverage=cues["negative_coverage"])
    return dict(status="present", reason=reason, value=test.title)


def examples():
    """Small synthetic cases. The two nail questions refer to separate digits."""
    return [
        dict(feature_id="regional_beauty", expected_status="present",
             cues=dict(visibility="clear", observed=["nail_boundary", "suitable_light",
                       "adjacent_objects_checked", "bright_red_field_on_nail"])),
        dict(feature_id="regional_beauty", expected_status="not_observable",
             cues=dict(visibility="occluded", limitation="Strap covers this plate.")),
        dict(feature_id="beauty_ponytail", expected_status="indeterminate",
             cues=dict(visibility="partial", observed=["convergence"],
                       note="Lengths converge but leave the frame.")),
        dict(feature_id="beauty_hair_sweep", expected_status="present",
             cues=dict(visibility="clear", observed=["hairline_owned", "head_orientation",
                                                     "strands_traced_backwards"])),
    ]
