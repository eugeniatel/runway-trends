"""Pairwise answer comparison. No scoring, acceptance thresholds or rollups."""

from dataclasses import dataclass
from decimal import Decimal, DecimalException, Inexact, localcontext
from typing import FrozenSet, Literal, Mapping, Optional, Union

from .catalog import feature_spec
from .interpretation import Answer, interpret


@dataclass(frozen=True)
class Comparison:
    outcome: Literal["equal", "unequal", "unknown", "incomparable", "not_applicable"]
    reason: str
    presence_equal: Optional[bool] = None
    depth: Optional[int] = None
    order: Optional[int] = None
    difference: Optional[Decimal] = None
    unit: Optional[str] = None
    shared: FrozenSet[str] = frozenset()
    left_only: FrozenSet[str] = frozenset()
    right_only: FrozenSet[str] = frozenset()

    @property
    def equal(self) -> Optional[bool]:
        return {"equal": True, "unequal": False}.get(self.outcome)


def _result(equal, reason, **details):
    return Comparison("equal" if equal else "unequal", reason, True, **details)


def _identity(left, right, depth):
    a, b = left.path, right.path
    common = min(len(a), len(b))
    if depth and depth > common:
        return Comparison("unknown", "Requested classification depth unresolved", True, common)
    level = depth or common
    if a[:level] != b[:level]:
        # D01's fallback has the same path length as shirt and blouse.
        if (level >= 3 and a[:2] == b[:2] and "shirt or blouse" in (a[2], b[2])
                and {a[2], b[2]} <= {"shirt or blouse", "shirt", "blouse"}):
            return Comparison("unknown", "Shirt or blouse unresolved", True, 2)
        return _result(False, "Different classifications", depth=level)
    if not depth and len(a) != len(b):
        return Comparison("unknown", "Agreement only at the broader parent", True, common)
    return _result(True, "Same supported classification", depth=level)


def _quantity(left, right, matched):
    a, b = left.quantity, right.quantity
    if a.dimension != b.dimension or a.unit != b.unit:
        return Comparison("incomparable", "Different dimensions or units", True)
    if matched is False or (left.feature_id != "garments_bag_dimension" and matched is not True):
        return Comparison("incomparable", "Unmatched or unverified measurement endpoints", True)
    # D62. Signed raw difference only. An optional ratio remains a separate
    # field on each Quantity. There is no conversion, tolerance or acceptance.
    with localcontext() as ctx:
        # Do not silently round long source decimals or expand an arbitrary
        # exponent into a multi-million-digit subtraction.
        ctx.prec = max(ctx.prec, len(left.value) + len(right.value))
        ctx.traps[Inexact] = True
        try:
            delta = a.amount - b.amount
        except DecimalException:
            return Comparison("incomparable", "Difference outside exact decimal range", True)
    return _result(a.amount == b.amount, "Original amount", difference=delta, unit=a.unit)


def compare_answers(left: Union[Answer, Mapping], right: Union[Answer, Mapping], *,
                    depth: Optional[int] = None, matched_endpoints: Optional[bool] = None) -> Comparison:
    """Compare a pair of readings of the same question.

    Plain Answers assume the caller has already aligned the local scope. For
    mappings include matching scope fields. Projected distances additionally
    require confirmed comparable landmarks and projection. Numeric differences
    are left minus right. Ordinal order is -1/0/+1 without interval scaling.
    """
    a = left if isinstance(left, Answer) else interpret(left)
    b = right if isinstance(right, Answer) else interpret(right)
    if depth is not None and (type(depth) is not int or depth < 1 or a.feature_id != "garments_identity"):
        raise ValueError("Specify a positive identity path depth only for object classification")
    if matched_endpoints is not None and type(matched_endpoints) is not bool:
        raise ValueError("Endpoint comparability must be explicit")
    for field in ("feature_id", "basis", "rule_revision", "qualifier", "family_id", "reference", "scope"):
        if getattr(a, field) != getattr(b, field):
            return Comparison("incomparable", "Different " + field)
    if a.participants != b.participants:
        from ..styling.pairs import _SYMMETRIC
        if (a.feature_id != "attachment" and a.feature_id not in _SYMMETRIC
                or set(a.participants) != set(b.participants)):
            return Comparison("incomparable", "Different participants or direction")
    if "not_applicable" in (a.status, b.status):
        return Comparison("not_applicable", "Outside the applicable population")
    if a.present is None or b.present is None:
        return Comparison("unknown", "Unresolved D38 answer")
    if a.unsupported or b.unsupported:
        return Comparison("incomparable", a.unsupported or b.unsupported)
    if a.present != b.present:
        return Comparison("unequal", "Presence versus inspected absence", False)
    if not a.present:
        return _result(True, "Both inspected absences")
    if a.value is None or b.value is None:
        if a.kind == "binary" and not (a.partial or b.partial):
            return _result(True, "Same binary proposition")
        return Comparison("unknown", "Presence without a specified variant", True)
    if a.path:
        return _identity(a, b, depth)
    if a.quantity:
        return _quantity(a, b, matched_endpoints)
    if a.labels:
        return _result(a.labels == b.labels, "Supported labels only", shared=a.labels & b.labels,
                       left_only=a.labels - b.labels, right_only=b.labels - a.labels)
    if a.partial or b.partial:
        return Comparison("unknown", "Only partial descriptions supported", True)
    if a.kind == "ordinal":
        levels = feature_spec(a.feature_id).terms
        if a.feature_id == "garments_shoulder_coverage":
            levels = levels[::-1]  # D04 least to greatest coverage
        x, y = levels.index(a.value), levels.index(b.value)
        return _result(x == y, "Ordered descriptions", order=(x > y) - (x < y))
    return _result(a.value == b.value, "Recorded terms")
