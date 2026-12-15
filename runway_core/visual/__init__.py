"""Offline visual draft orchestration for one appearance in one state.

From a migrated work DB use Phase 2 matched subject views, Phase 3 entities
and relationships, then install_rules(db) and use its revisions. See
python3 -m runway_core.visual --help and the example command for the JSON plan.
One key per question. For an intentional revision supply previous explicitly.
View tokens v1, v2, ... follow plan order, even when a view is withheld.
An optional subject_box [left, top, right, bottom] uses normalized image
coordinates to localize a matched subject without creating a derivative.
For source attribution use basis="claim", claims=[revision] and mapping with
mapped_by and cues. The caller supplies the interpretation of the statement.
Use pass="motion" for temporal questions and pass="composition" for whole-look
questions. Other questions default to features or relationships.

Call run(db, plan, adapter) or start(db, plan, adapter), then resume(db, id,
adapter, retry=True) for a failed attempt. FixtureAdapter replays synthetic
cues. JsonAdapter takes a version and a trusted stateless local exchange
function. No external model, runtime, media extraction or calibration is
included. Review the ledger for incomplete inspections, withheld views and
unresolved claims. Only observation drafts are persisted, never acceptances.
"""

from .adapters import Adapter, FixtureAdapter, JsonAdapter
from .domains import DOMAINS, catalog, install_rules
from .prompts import PASSES, VERSION, ZONES
from .runner import resume, run, start, status
