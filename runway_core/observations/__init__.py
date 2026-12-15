"""Persistent research observations on a migrated SQLite connection.

Call install_rules(db) once per work database. Use Phase 2 intake and review
for appearances, states and visual matches. record() requires the exact
rule_revision and each visual match_revision. For example, after matching
'front' in the Phase 2 synthetic case with event ID 'example'::

    versions = install_rules(db)
    add_entity(db, 'example', 'a', 'wearer', 'subject', 'wearer')
    add_entity(db, 'example', 'a', 'shoe', 'physical_item', 'shoe', subject_id='wearer')
    revision = record(db, 'example', 'shoe', 'toe_exposure', 'present',
                      rule_revision=versions['toe_exposure'], region='toe', side='left',
                      author='fixture', origin='software', method='example-v1',
                      reason='Synthetic example',
                      evidence=[dict(view_id='front', match_revision=1,
                                     visibility='clear', clue='Opening at toe')])

Use detail(db, 'example', revision) for exact history, current(db, 'example')
for valid visual drafts, current_results(db, 'example') for supported derived
results and stale(db, 'example') to identify invalidated work.
Stages and origin are provenance, never authentication or automatic acceptance.
"""

from .entities import add_claim, add_entity, add_family, add_relationship, entity
from .readings import STAGES, STATUSES, current, record
from .registry import coverage, define_rule, install_rules, rule
from .results import derive, detail, history, stale, trace
from .results import current as current_results
from .support import blind_packet, packet_key
