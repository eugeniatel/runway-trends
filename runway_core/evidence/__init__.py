"""Offline evidence registry. Pass a migrated sqlite3 connection with foreign keys on.

    from runway_core import evidence as ev
    ev.intake(db, ev.synthetic_case("example"))
    ev.review(db, "example", "front", "matched", "a", reviewer="fixture",
              basis="Notched collar and braid", expected_revision=0)
    ev.review(db, "example", "front", "disputed", "a", reviewer="fixture",
              basis="Conflicting braid location", expected_revision=1)

Only evidence_current_matches supplies supported links. Inspect the synthetic
packet with python3 -m runway_core.evidence example. No operation reads media.
"""
from .intake import intake, synthetic_case, legacy_packet, preview, registry, Quarantined
from .review import review, history, proposals, record_order, assess
from .rights import permissions, set_permission, require_use
from .coverage import coverage, records
