"""Isolated D38/D44 calculations and a descriptive binary D220 comparison.

The caller defines the canonical frame before examining evidence. A unit ID
must encode the required grain, including participants and state when relevant.
Supply one adjudicated reading per unit and proposition, never one per image.
"""

from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from math import comb
from typing import Iterable, Mapping, Tuple


STATUSES = ("present", "absent", "indeterminate", "not_observable",
            "not_examined", "not_applicable", "conflicting")


def _label(value, name):
    if not isinstance(value, str) or not value or value.strip() != value:
        raise ValueError(f"Expected a nonempty, trimmed {name}")


@dataclass(frozen=True)
class Reading:
    unit_id: str
    status: str
    negative_supported: bool = False
    disputed: bool = False  # Eligibility, independent of the conditional status.

    def __post_init__(self):
        _label(self.unit_id, "unit ID")
        if self.status not in STATUSES:
            raise ValueError(f"Unknown D38 status: {self.status!r}")
        if self.negative_supported is not (self.status == "absent"):
            raise ValueError("Only a supported absence takes negative_supported=True")
        if type(self.disputed) is not bool or (self.disputed and self.status == "not_applicable"):
            raise ValueError("Disputed eligibility needs a conditional D38 reading")


def _frame(unit_ids):
    if isinstance(unit_ids, str):
        raise ValueError("Use a collection of IDs")
    ids = tuple(unit_ids)
    for unit_id in ids:
        _label(unit_id, "unit ID")
    if len(set(ids)) != len(ids):
        raise ValueError("Repeated unit in denominator")
    return ids


def _index(ids, rows, row_type):
    allowed = set(ids)
    result = {}
    for row in rows:
        if not isinstance(row, row_type):
            raise TypeError(f"Expected {row_type.__name__}")
        if row.unit_id not in allowed:
            raise ValueError(f"Unit outside denominator: {row.unit_id}")
        if row.unit_id in result:
            raise ValueError(f"Multiple readings for {row.unit_id} require reconciliation")
        result[row.unit_id] = row
    return result


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


@dataclass(frozen=True)
class Count:
    scope: str
    feature: str
    present: int
    absent: int
    indeterminate: int
    not_observable: int
    not_examined: int
    not_applicable: int
    conflicting: int
    missing_ids: Tuple[str, ...]

    @property
    def unresolved(self):
        return self.indeterminate + self.not_observable + self.not_examined + self.conflicting

    @property
    def eligible(self):
        return self.present + self.absent + self.unresolved

    @property
    def minimum(self):
        return _ratio(self.present, self.eligible)

    @property
    def maximum(self):
        return _ratio(self.present + self.unresolved, self.eligible)

    @property
    def resolved_share(self):
        return _ratio(self.present, self.present + self.absent)

    @property
    def coverage(self):
        return _ratio(self.present + self.absent, self.eligible)

    def as_dict(self):
        return dict(vars(self), unresolved=self.unresolved, eligible=self.eligible,
                    minimum=self.minimum, maximum=self.maximum,
                    resolved_share=self.resolved_share, coverage=self.coverage)


def prevalence(unit_ids: Iterable[str], observations: Iterable[Reading], *,
               scope: str, feature: str) -> Count:
    """D44 missing-classification bounds conditional on accepted labels."""
    _label(scope, "scope")
    _label(feature, "feature")
    ids = _frame(unit_ids)
    rows = _index(ids, observations, Reading)
    disputed = [r.unit_id for r in rows.values() if r.disputed]
    if disputed:
        raise ValueError(f"Disputed eligibility requires scenarios: {disputed}")
    missing = tuple(i for i in ids if i not in rows)
    totals = Counter(row.status for row in rows.values())
    totals["not_examined"] += len(missing)
    return Count(scope, feature, missing_ids=missing, **{s: totals[s] for s in STATUSES})


def eligibility_scenarios(unit_ids: Iterable[str], observations: Iterable[Reading],
                          assignments: Mapping[str, Mapping[str, bool]], *,
                          scope: str, feature: str) -> Mapping[str, Count]:
    """Recompute each feasible joint assignment. Never pool changing bases.

    The caller supplies defensible alternatives and preserves any dependencies.
    A disputed unit's status is conditional on inclusion. For changing statuses
    or identities, recompute the full frame for each alternative separately.
    """
    ids = _frame(unit_ids)
    rows = _index(ids, observations, Reading)
    disputed = {r.unit_id for r in rows.values() if r.disputed}
    if not disputed or not assignments:
        raise ValueError("Expected disputed units and explicit assignments")
    results = {}
    for name, assignment in assignments.items():
        _label(name, "scenario")
        if set(assignment) != disputed or any(type(v) is not bool for v in assignment.values()):
            raise ValueError("Assign a boolean to every disputed unit and no other units")
        resolved = (replace(r, disputed=False) if assignment.get(r.unit_id, True)
                    else Reading(r.unit_id, "not_applicable") for r in rows.values())
        results[name] = prevalence(ids, resolved, scope=scope, feature=feature)
    return results


def conjunction(unit_id: str, readings: Iterable[Reading]) -> Reading:
    """AND of distinct claims on one aligned unit, requiring joint eligibility.

    Include every operand, using not_examined for missing claims. The identity
    must include a shared state for simultaneous claims. Co-presence alone
    cannot establish a relationship such as overlap.
    """
    parts = tuple(readings)
    if len(parts) < 2 or any(r.unit_id != unit_id for r in parts):
        raise ValueError("Need two or more claims on the same scoped unit")
    statuses = {r.status for r in parts}
    if "not_applicable" in statuses:
        return Reading(unit_id, "not_applicable")
    disputed = any(r.disputed for r in parts)
    if "absent" in statuses:
        return Reading(unit_id, "absent", negative_supported=True, disputed=disputed)
    unknowns = statuses - {"present"}
    if not unknowns:
        status = "present"
    elif len(unknowns) == 1:
        status = next(iter(unknowns))
    else:
        status = "indeterminate"  # Keep the original reasons on the operands.
    return Reading(unit_id, status, disputed=disputed)


@dataclass(frozen=True)
class Pairing:
    unit_id: str
    section: str
    makeup: str
    outfit: str

    def __post_init__(self):
        _label(self.unit_id, "unit ID")
        _label(self.section, "section")
        if any(x not in ("warm", "cool") for x in (self.makeup, self.outfit)):
            raise ValueError("This example requires two resolved warm/cool labels")


@dataclass(frozen=True)
class Agreement:
    units: int
    observed: int
    allocations: int
    mean_agreements: Fraction
    section_allocations: int
    section_mean_agreements: Fraction


def _alternatives(groups):
    allocations = 1
    expected = Fraction(0)
    for group in groups:
        n = len(group)
        makeup = sum(p.makeup == "warm" for p in group)
        outfits = sum(p.outfit == "warm" for p in group)
        # Choose warm slots once. Each slot has warm probability makeup / n.
        allocations *= comb(n, makeup)
        expected += Fraction(makeup * outfits + (n - makeup) * (n - outfits), n)
    return allocations, expected


def matched_agreement(unit_ids: Iterable[str], pairings: Iterable[Pairing]) -> Agreement:
    """D220 descriptive allocation counts and means for a complete binary frame.

    Hold outfits fixed. Preserve makeup label counts across the frame, then
    within each predeclared section. One allocation includes only the observed
    assignment. No test of intent, significance or exchangeability is implied.
    """
    ids = _frame(unit_ids)
    rows = _index(ids, pairings, Pairing)
    if not ids or len(rows) != len(ids):
        raise ValueError("Expected a nonempty, fully paired frame")
    sections = defaultdict(list)
    for p in rows.values():
        sections[p.section].append(p)
    observed = sum(p.makeup == p.outfit for p in rows.values())
    return Agreement(len(ids), observed, *_alternatives([rows.values()]),
                     *_alternatives(sections.values()))
