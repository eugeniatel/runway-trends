"""D45/D46. Stored questions and recording constraints, no inference engine."""

import json
import re
from pathlib import Path

from .definitions import DEFINITIONS, EDITION
from .storage import atomic, dump, one, rows, text, token

REGISTER = Path(__file__).resolve().parents[2] / "methodology" / "README.md"
KINDS = {"appearance", "subject", "physical_item", "visible_form", "component",
         "layer", "region", "relationship"}
LIST_FIELDS = {"decisions", "aliases", "variants", "entities", "bases", "supporting",
               "exclusions", "alternatives", "combinations"}
TEXT_FIELDS = {"preferred", "parent", "question", "required_evidence", "negative_evidence",
               "fallback", "unit", "denominator", "validation"}


def _references():
    register = REGISTER.read_text(encoding="utf-8")
    links = dict(re.findall(r"^\| \[(D\d+) [^\]]+\]\(([^)]+)\)", register, re.M))
    if EDITION not in register or set(links) != {f"D{i:02}" for i in range(1, 223)}:
        raise ValueError("Reconcile the recording definitions with the written register")
    return links


def _validate(definition):
    if not isinstance(definition, dict) or set(definition) != LIST_FIELDS | TEXT_FIELDS:
        raise ValueError("Incomplete or unrecognized definition fields")
    text(*(definition[k] for k in TEXT_FIELDS))
    for field in LIST_FIELDS:
        values = definition[field]
        if not isinstance(values, list):
            raise ValueError(f"Expected a list for {field}")
        text(*values)
        if len(values) != len(set(values)):
            raise ValueError(f"Duplicate {field}")
    if (not definition["decisions"] or not set(definition["decisions"]) <= _references().keys()
            or not definition["entities"] or not set(definition["entities"]) <= KINDS
            or not definition["bases"] or not set(definition["bases"]) <= {"visual", "claim"}):
        raise ValueError("Expected registered decisions, entities and observation bases")


@atomic
def define_rule(db, feature_id, definition, *, author, reason, previous=None, methodology=EDITION):
    """Install or supersede a recording definition. Never edits the written method."""
    text(feature_id, author, reason, methodology)
    _validate(definition)
    if previous is not None:
        token(previous)
    before = db.execute("SELECT max(rule_revision) FROM obs_rules WHERE feature_id=?",
                        (feature_id,)).fetchone()[0]
    if previous != before:
        raise ValueError("Stale or mismatched rule revision")
    return db.execute("""INSERT INTO obs_rules
        (feature_id,methodology,definition,previous,author,reason) VALUES (?,?,?,?,?,?)""",
                      (feature_id, methodology, dump(definition), previous, author, reason)).lastrowid


@atomic
def install_rules(db):
    """Seed missing starter questions. A later local revision must survive a rerun."""
    for feature, definition in DEFINITIONS.items():
        if not db.execute("SELECT 1 FROM obs_rules WHERE feature_id=?", (feature,)).fetchone():
            define_rule(db, feature, definition, author="runway_core.observations",
                        reason="Starter recording definition from the written register")
    return {feature: rule(db, feature)["rule_revision"] for feature in DEFINITIONS}


def rule(db, feature_id, rule_revision=None):
    """Return the current definition or a pinned historical one."""
    text(feature_id)
    if rule_revision is not None:
        token(rule_revision)
    r = one(db, """SELECT * FROM obs_rules WHERE feature_id=? AND (? IS NULL OR rule_revision=?)
                   ORDER BY rule_revision DESC LIMIT 1""", (feature_id, rule_revision, rule_revision),
            "Unknown feature or rule revision. Install or define the recording rule first")
    r["definition"] = json.loads(r["definition"])
    return r


def coverage(db):
    links = _references()
    entries = rows(db, """SELECT feature_id, max(rule_revision) AS rule_revision FROM obs_rules
                           GROUP BY feature_id ORDER BY feature_id""")
    cited = set()
    for entry in entries:
        saved = rule(db, entry["feature_id"])
        entry.update(methodology=saved["methodology"], decisions=saved["definition"]["decisions"])
        cited.update(entry["decisions"])
    return dict(authority="methodology/README.md", edition=EDITION, registered=len(links),
                scope="Recording guidance and structural checks only. No visual inference or validation.",
                features=entries, referenced={d: "methodology/" + links[d] for d in sorted(cited)},
                unreferenced=[d for d in links if d not in cited])
