"""Research preflight for D42/D178. Running this module only audits links.

Prepare the complete exposure ledger for one declared task, including all
development cases. A representative sample requires independent selection
of whole groups. Keep targeted challenges separate. Check preflight before
tuning and freeze predictions before revealing independent reference labels.
These checks inspect supplied IDs and declarations. They cannot discover an
unrecorded replay or certify reviewer independence.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Iterable, Mapping, Optional, Tuple


_GALLERY = re.compile(
    r"https://www\.vogue\.com/fashion-shows/spring-2027-ready-to-wear/"
    r"maison-martin-margiela/slideshow/collection#([1-9][0-9]?)"
)
_PHOTO = re.compile(
    r"https://assets\.vogue\.com/photos/[0-9a-f]{24}/master/w_[0-9]+,c_limit/"
    r"([0-9]{5})-maison-margiela-spring-2027-ready-to-wear-credit-gorunway\.jpg"
)


def margiela_positions(text: str):
    """Direct links to Vogue SS27 full looks only. Gaps remain exposure-unknown."""
    result = set()
    for url in re.findall(r'https?://[^\s<>\])"]+', text):
        match = _GALLERY.fullmatch(url) or _PHOTO.fullmatch(url)
        if match and 1 <= int(match[1]) <= 62:
            result.add(int(match[1]))
    return result


def audit_methodology(directory=Path(__file__).resolve().parents[1] / "methodology"):
    """Read the local Markdown register and chapters. Do not follow any URL."""
    by_file = {p.name: sorted(margiela_positions(p.read_text(encoding="utf-8")))
               for p in sorted(Path(directory).glob("*.md"))}
    return {"casebook": by_file["05-visual-cases.md"],
            "all": sorted({position for values in by_file.values() for position in values}),
            "by_file": by_file}


@dataclass(frozen=True)
class Case:
    view_id: str
    appearance_id: str
    capture_id: str  # Root capture shared by all crops, copies and replays.
    split: str
    exposure: str = "unknown"  # Prior exposure to the task before splitting.
    family_id: Optional[str] = None  # Canonical near-duplicate cluster.


def _require_id(value):
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("Supply nonempty, trimmed identifiers")


def preflight(cases: Iterable[Case], *, unseen_designs=False,
              whole_sequences: Optional[Mapping[str, Iterable[str]]] = None) -> Tuple[Case, ...]:
    """Check partitions at every required level before opening the blind set.

    Use globally unique appearance and capture IDs. For unfamiliar designs,
    assign a verified family (including singletons) to every appearance.
    Supply all complete sequence rosters for a whole-sequence evaluation.
    """
    cases = tuple(cases)
    if not cases or type(unseen_designs) is not bool:
        raise ValueError("Expected a nonempty ledger and explicit boolean design policy")
    views = set()
    ownership = {}
    families = {}

    def reserve(kind, key, split):
        _require_id(key)
        if ownership.setdefault((kind, key), split) != split:
            raise ValueError(f"{kind} {key} crosses partitions")

    for case in cases:
        _require_id(case.view_id)
        if case.view_id in views:
            raise ValueError("Duplicate view ID")
        views.add(case.view_id)
        if case.split not in ("development", "calibration", "blind"):
            raise ValueError("Unknown partition")
        if case.exposure not in ("unknown", "exposed", "unseen"):
            raise ValueError("Unknown prior exposure label")
        if case.split != "development" and case.exposure != "unseen":
            raise ValueError("Calibration and blind data require verified unseen exposure")
        reserve("appearance", case.appearance_id, case.split)
        reserve("capture", case.capture_id, case.split)
        if unseen_designs:
            reserve("family", case.family_id, case.split)
            if families.setdefault(case.appearance_id, case.family_id) != case.family_id:
                raise ValueError("Conflicting family IDs within one appearance")

    if whole_sequences is not None:
        roster = set()
        for sequence, members in whole_sequences.items():
            if isinstance(members, str):
                raise ValueError("Expected a sequence roster")
            members = tuple(members)
            if not members:
                raise ValueError("Empty sequence")
            for appearance in members:
                _require_id(appearance)
                if appearance in roster:
                    raise ValueError("Duplicate sequence membership")
                roster.add(appearance)
                split = ownership.get(("appearance", appearance))
                if split is None:
                    raise ValueError("Missing sequence member")
                reserve("sequence", sequence, split)
        if roster != {c.appearance_id for c in cases}:
            raise ValueError("Missing sequence assignment")
    return cases


@dataclass(frozen=True)
class Frozen:
    method: str  # Version of the rule, evidence and prediction procedure.
    feature: str
    selection: str
    cases: Tuple[Case, ...]
    predictions: Tuple[Tuple[str, str], ...]


def freeze(cases, predictions: Mapping[str, str], *, method, feature, selection,
           unseen_designs=False, whole_sequences=None) -> Frozen:
    """Lock one prediction per eligible blind appearance for one synthetic task.

    Explicit abstentions follow inspection. Silent omissions count as unexamined.
    This value snapshot provides no access control or proof of chronology.
    """
    _require_id(method)
    _require_id(feature)
    if selection not in ("representative", "targeted"):
        raise ValueError("Declare one selection design per sample")
    ledger = preflight(cases, unseen_designs=unseen_designs, whole_sequences=whole_sequences)
    ids = {c.appearance_id for c in ledger if c.split == "blind"}
    if not ids or set(predictions) - ids:
        raise ValueError("Predictions must address a nonempty blind sample only")
    if any(v not in ("present", "absent", "abstain", "not_examined") for v in predictions.values()):
        raise ValueError("Unknown binary decision")
    decisions = tuple((i, predictions.get(i, "not_examined")) for i in sorted(ids))
    return Frozen(method, feature, selection, ledger, decisions)


@dataclass(frozen=True)
class Reference:
    status: str
    adequate_evidence: bool
    audit_minutes: float
    owner_minutes: float  # Additional time, excluded from audit_minutes.

    def __post_init__(self):
        if self.status not in ("present", "absent", "indeterminate", "not_observable",
                               "not_examined", "conflicting"):
            raise ValueError("Require an eligible D38 reference")
        if type(self.adequate_evidence) is not bool:
            raise ValueError("Declare evidence adequacy")
        if self.status in ("present", "absent") and not self.adequate_evidence:
            raise ValueError("Reference resolution requires adequate evidence")
        if self.status == "not_observable" and self.adequate_evidence:
            raise ValueError("Unobservable references lack adequate evidence")
        for minutes in (self.audit_minutes, self.owner_minutes):
            if type(minutes) not in (float, int) or not isfinite(minutes) or minutes < 0:
                raise ValueError("Expected finite nonnegative review minutes")


def score(frozen: Frozen, references: Mapping[str, Reference]):
    """D42 binary example. Retain unresolved references and missed positives."""
    if set(references) != {i for i, _ in frozen.predictions}:
        raise ValueError("Supply one reference, including any unresolved, per blind unit")
    table = Counter((references[i].status, choice) for i, choice in frozen.predictions)
    decisions = Counter(choice for _, choice in frozen.predictions)
    statuses = Counter(r.status for r in references.values())
    tp, fp = table["present", "present"], table["absent", "present"]
    tn, fn = table["absent", "absent"], table["present", "absent"]
    n = len(references)
    accepted = decisions["present"] + decisions["absent"]
    verified = tp + fp + tn + fn
    adequate = sum(r.adequate_evidence for r in references.values())

    def rate(a, b):
        return a / b if b else None

    return {
        "method": frozen.method, "feature": frozen.feature, "selection": frozen.selection,
        "eligible": n, "decisions": dict(decisions), "references": dict(statuses),
        "true_positive": tp, "false_positive": fp, "true_negative": tn,
        "contradicted_absences": fn, "missed_positives": statuses["present"] - tp,
        "unverifiable_positives": decisions["present"] - tp - fp,
        "unverifiable_absences": decisions["absent"] - tn - fn,
        "precision": rate(tp, tp + fp), "recall": rate(tp, statuses["present"]),
        "false_absence": rate(fn, tn + fn), "accuracy": rate(tp + tn, verified),
        "adequate_evidence": adequate, "evidence_coverage": rate(adequate, n),
        "inspection_completion": rate(n - decisions["not_examined"], n),
        "automated_coverage": rate(accepted, n),
        "audit_minutes": sum(r.audit_minutes for r in references.values()),
        "owner_minutes": sum(r.owner_minutes for r in references.values()),
        "owner_cases": sum(r.owner_minutes > 0 for r in references.values()),
    }


if __name__ == "__main__":
    print(json.dumps(audit_methodology(), indent=2))
