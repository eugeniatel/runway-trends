"""In-memory observations for one collection. The caller supplies aligned views.

Only record() appends assessments. A revision ID is a concurrency token, not a
confidence score. Blind packets separate the annotation task from prior labels.
This local experiment provides no authentication or access control.
"""

import sqlite3
from dataclasses import astuple, dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Unit:
    look_id: str
    subject_id: str
    kind: str
    region: str = "whole"
    side: str = "all"
    state: str = "whole"
    relation: str = ""
    target_id: str = ""


@dataclass(frozen=True)
class Evidence:
    view_id: str
    clue: str
    visibility: Optional[str] = None


def connect():
    """Create an independent empty experiment with no filesystem database."""
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
    return db


def _memory_only(db):
    if any(row[2] for row in db.execute("PRAGMA database_list")):
        raise ValueError("Observations require an in-memory database")


def _require_text(*values):
    if not all(isinstance(v, str) and v and v == v.strip() for v in values):
        raise ValueError("Expected nonempty, trimmed text")


def add_view(db, view_id, look_id, source, locator, *, capture=None,
             basis="visual", scope="look", subject_id=None):
    """Crops and syndicated copies share a capture ID. Omit only for a new capture."""
    _memory_only(db)
    capture = view_id if capture is None else capture
    _require_text(view_id, source, locator, capture)
    if scope != "collection":
        _require_text(look_id)
    if scope == "subject":
        _require_text(subject_id)
    with db:
        db.execute("INSERT INTO source_views VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (view_id, look_id, source, locator, capture, basis, scope, subject_id))


def blind_packet(db, look_id):
    """Give a reviewer the visual references only, even for an unexamined look."""
    views = db.execute("""SELECT view_id, locator FROM source_views
                           WHERE look_id = ? AND basis = 'visual' ORDER BY view_id""",
                       (look_id,))
    return [dict(row) for row in views]


def evidence_for(db, revision_id):
    rows = db.execute("""SELECT v.*, e.clue, e.visibility FROM evidence e JOIN source_views v USING (view_id)
                         WHERE e.revision_id = ? ORDER BY v.view_id, e.clue""", (revision_id,))
    return [dict(row) for row in rows]


def _check_evidence(db, unit, basis, status, evidence, negative_supported, reason):
    if negative_supported is not (status == "absent"):
        raise ValueError("Only absence requires explicit confirmation of negative coverage")
    if status == "not_examined" and evidence:
        raise ValueError("An unexamined proposition cannot cite an inspection")
    if not evidence and status != "not_examined":
        if status not in ("not_observable", "not_applicable") or not reason.strip():
            raise ValueError("Missing supporting evidence or visibility reason")
    if status in ("present", "absent") and not any(
            item.visibility in (None, "clear", "partial") for item in evidence):
        raise ValueError("Unusable views alone cannot settle the proposition")
    captures = set()
    for item in evidence:
        _require_text(item.view_id, item.clue)
        view = db.execute("SELECT * FROM source_views WHERE view_id = ?", (item.view_id,)).fetchone()
        if not view or view["look_id"] != unit.look_id or view["basis"] != basis:
            raise ValueError("Evidence must match the appearance and observation basis")
        if view["scope"] == "subject" and view["subject_id"] != unit.subject_id:
            raise ValueError("Evidence is scoped to another subject")
        if basis == "claim" and view["scope"] == "look" and unit.kind != "look":
            raise ValueError("A general look claim cannot establish a specific subject")
        captures.add(view["capture"])
    if status == "conflicting" and len(captures) < 2:
        raise ValueError("Preserve both conflicting views or claims")


def _head(db, unit_id, proposition, basis, stage, reviewer):
    row = db.execute("""SELECT revision_id FROM current_observations
                        WHERE unit_id = ? AND proposition = ? AND basis = ?
                        AND stage = ? AND reviewer = ?""",
                     (unit_id, proposition, basis, stage, reviewer)).fetchone()
    return row[0] if row else None


def record(db, unit, proposition, status, *, author, method, evidence=(), reason="",
           negative_supported=False, basis="visual", stage="draft", previous=None,
           draft_revision=None):
    """Append a scoped reading. On edits name the exact previous revision and why.

    A reviewed submission also names the current draft it checked. Each blind
    reviewer starts a separate stream without any draft link. An absent answer
    requires explicit confirmation that all relevant areas were inspected.
    """
    _memory_only(db)
    fields = astuple(unit)
    _require_text(*fields[:6], proposition, author, method)
    if unit.relation or unit.target_id:
        _require_text(unit.relation, unit.target_id)
    if previous is not None:
        _require_text(reason)
    if stage not in ("draft", "blind", "reviewed") or basis not in ("visual", "claim"):
        raise ValueError("Invalid review stage or evidence basis")
    if any(token is not None and (type(token) is not int or token < 1)
           for token in (previous, draft_revision)):
        raise ValueError("A revision ID must be a positive integer")
    if (stage == "reviewed") != (draft_revision is not None):
        raise ValueError("Only a reviewed assessment requires a draft revision")
    if stage == "blind" and basis != "visual":
        raise ValueError("Blind assessments use visual evidence only")
    reviewer = author if stage == "blind" else ""
    evidence = tuple(dict.fromkeys(evidence))
    with db:
        if stage == "blind" and db.execute(
                """SELECT 1 FROM revisions JOIN units USING (unit_id)
                   WHERE look_id = ? AND author = ? AND stage <> 'blind'""",
                (unit.look_id, author)).fetchone():
            raise ValueError("Reviewer already contributed to this look outside blind review")
        _check_evidence(db, unit, basis, status, evidence, negative_supported, reason)
        db.execute("""INSERT INTO units
                      (look_id, subject_id, kind, region, side, state, relation, target_id)
                      VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING""", fields)
        unit_id = db.execute("""SELECT unit_id FROM units WHERE
                                (look_id, subject_id, kind, region, side, state, relation, target_id)
                                = (?, ?, ?, ?, ?, ?, ?, ?)""", fields).fetchone()[0]
        if previous != _head(db, unit_id, proposition, basis, stage, reviewer):
            raise ValueError("Stale or mismatched previous revision")
        if stage == "reviewed" and draft_revision != _head(db, unit_id, proposition, basis, "draft", ""):
            raise ValueError("Stale or mismatched draft revision")
        revision = db.execute("""INSERT INTO revisions
            (unit_id, proposition, basis, status, negative_supported, reason, method,
             author, stage, reviewer, previous, draft_revision)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (unit_id, proposition, basis, status, negative_supported, reason, method,
             author, stage, reviewer, previous, draft_revision)).lastrowid
        db.executemany("INSERT INTO evidence VALUES (?, ?, ?, ?)",
                       [(revision, *astuple(item)) for item in evidence])
    return revision


def current(db, proposition, *, basis="visual", stage="draft", reviewer=""):
    """One current row per scoped unit in a named assessment stream."""
    _require_text(proposition)
    if stage not in ("draft", "blind", "reviewed") or basis not in ("visual", "claim"):
        raise ValueError("Invalid review stage or evidence basis")
    if (stage == "blind") != bool(reviewer):
        raise ValueError("Select one reviewer for blind assessments only")
    rows = db.execute("""SELECT * FROM current_observations
                         WHERE proposition = ? AND basis = ? AND stage = ? AND reviewer = ?
                         ORDER BY unit_id""", (proposition, basis, stage, reviewer))
    return [dict(row, negative_supported=bool(row["negative_supported"])) for row in rows]
