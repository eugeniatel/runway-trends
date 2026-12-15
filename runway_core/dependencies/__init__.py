"""Explicit, JSON-compatible pins for derived research results (D45, D180).

    from runway_core import dependencies as dep
    pin = dep.derive(db, "E", "finding", "sequence", inputs=[
        dep.measurement("E", count_revision), dep.order("E", "pair", order_revision)],
        scope=scope, payload=analysis, method=method, author=author, reason=reason)

Use observations.detail/trace with pin["event_id"] and pin["revision"]. The
typed write API never accepts integer inputs. observations.derive also accepts
the dictionaries below, or the original observation-only integer lists.
A pin identifies a record. It does not establish its currency or truth.
"""


def observation(event_id, revision, *, kind="observation"):
    """Observation ledger, including claims, transformations, measurements and findings."""
    return dict(namespace="observation", event_id=event_id, kind=kind, revision=revision)


def measurement(event_id, revision, *, kind="measurement"):
    """Measurement ledger, including the roster, split, predictions and audit kinds."""
    return dict(namespace="measurement", event_id=event_id, kind=kind, revision=revision)


def population(event_id, revision):
    """A frozen roster, without depending on the subsequent readings."""
    return measurement(event_id, revision, kind="roster")


def family(db, event_id, family_id, revision):
    """Pin a named family's measured candidate roster, including unresolved cells.

    For a single membership judgment use observation() instead. This function
    does not infer groups or define a second notion of eligible candidates.
    """
    from ..measurement.storage import require
    from ..observations.storage import text

    text(family_id)
    data = require(db, event_id, revision, "measurement")
    if data["feature_id"] != "family_membership" or data["family_id"] != family_id:
        raise ValueError("Expected a membership measurement for this family")
    return measurement(event_id, revision)


def order(event_id, order_id, revision):
    """One named precedence review and its endpoint matches, never inferred adjacency."""
    return dict(namespace="evidence", event_id=event_id, kind="order",
                order_id=order_id, revision=revision)


def match(event_id, view_id, revision):
    """An exact supported subject-view match, independent of publisher position."""
    return dict(namespace="evidence", event_id=event_id, kind="match",
                view_id=view_id, revision=revision)


def assessment(event_id, target_id, view_id, revision):
    """Diagnostic coverage for this target and view, including its match pin."""
    return dict(namespace="evidence", event_id=event_id, kind="assessment",
                target_id=target_id, view_id=view_id, revision=revision)


def _revision(pin, event_id, namespace, kind):
    from ..observations.storage import token

    if (not isinstance(pin, dict) or set(pin) != {"namespace", "event_id", "kind", "revision"}
            or (pin["namespace"], pin["event_id"], pin["kind"]) != (namespace, event_id, kind)):
        raise ValueError(f"Expected a typed {namespace} {kind} pin for this event")
    token(pin["revision"])
    return pin["revision"]


def derive(db, event_id, kind, result_id, *, inputs, challenges=(), references=(),
           previous=None, **fields):
    """Append supplied analysis and return an observation-ledger pin.

    Pass the prior result pin in previous to revise even a stale head. Supply
    the replacement text, calculations and all inputs explicitly each time.
    """
    from ..observations.results import derive as save

    for group in (inputs, challenges, references):
        if not isinstance(group, (list, tuple)) or any(not isinstance(pin, dict) for pin in group):
            raise ValueError("Use typed dependency pins only")
    if previous is not None:
        previous = _revision(previous, event_id, "observation", kind)
    revision = save(db, event_id, kind, result_id, inputs=inputs, challenges=challenges,
                    references=references, previous=previous, **fields)
    return observation(event_id, revision, kind=kind)


def recalculate(db, event_id, *, previous, roster, author, reason, scenarios=None):
    """Rerun an existing count with an explicitly chosen current roster.

    No implicit roster rebinding, scenario inference, rewriting of findings
    or unlocking of frozen predictions. Use derive(previous=...) separately.
    """
    from ..measurement import detail, measure
    from ..measurement.storage import require

    prior = _revision(previous, event_id, "measurement", "measurement")
    population_id = _revision(roster, event_id, "measurement", "roster")
    old = detail(db, event_id, prior)
    if old["kind"] != "measurement" or old["superseded_by"] is not None:
        raise ValueError("Pin the latest measurement in previous")
    frame = require(db, event_id, population_id, "roster")
    question = ("feature_id", "basis", "family_id", "unit", "qualifier", "value")
    if any(frame.get(k) != old["payload"].get(k) for k in question):
        raise ValueError("Recalculation needs a roster for the same question and counting unit")
    revision = measure(db, event_id, old["name"], roster_revision=population_id,
                       previous=prior, scenarios=scenarios, author=author, reason=reason)
    return measurement(event_id, revision)
