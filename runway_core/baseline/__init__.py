"""Offline Phase 17 development baselines (Edition 5, D38, D42, D44–46, D166–168).

Use fresh private paths from the checkout with Python 3.9+ and the standard library.

    umask 077
    mkdir -p work && out=$(mktemp -d work/baseline.XXXXXXXX) &&
    python3 -B -m runway_core.baseline capture work/first-draft.json > "$out/before.json" &&
    python3 -B -m runway_core.baseline capture work/next-draft.json > "$out/after.json" &&
    python3 -B -m runway_core.baseline compare "$out/before.json" "$out/after.json"

Capture takes the full output of recognition analyze. It checks the automatic
digest, roster and derived results, including a separate replay of exposed
checks if supplied. It never opens images, weights, earlier inputs or a database.
Keep the draft and baseline together. A checksum detects change against a
trusted copy. It cannot authenticate a producer, a supplied hash or a label.
Use recognition recheck separately for an authorized replay from photographs.

capture records the toolkit and method present when summarizing the draft.
The method digest covers a canonical map from each methodology filename to
its file SHA-256. source records draft-reported metadata and canonical hashes.
New drafts record producer fingerprints separately from capture. Original Phase
17 drafts lack these fields. Comparisons involving them remain qualified.

metrics counts scheduled detector cells after the foreground veto, including
every open cell. Geometry is the projected outline subset. Review counts
queued positions by priority. with_open and with_veto can overlap priorities.
Similarity counts unordered position pairs overall, within each gallery and
across galleries. usable means a non-null ensemble score. In exposed, opposites
use jointly resolved cells. Prior positives exclude disputes. A missing positive
splits into explicit negative and unresolved. Retrieval uses all selected links
per earlier reading, including unscored links. Ranks use scored within-gallery
neighbors and include only ties wholly inside five. Nonadjacent excludes
consecutive positions. A missing earlier comparison is null. Zero denominators
give no estimate.

Compare reports changed counts only, after minus before. Check status, drift,
skipped and changed_outputs before interpreting changes. Changed populations
or methods block deltas. Other setup changes qualify them. A change in jointly
resolved cells blocks the opposite-count delta. Changed scored neighbors block
rank deltas. Only configuration links get flags for declining retrieval.
Flags mark possible operational regressions only. An empty change list cannot
establish identical readings, improvement or independent accuracy.
"""

from copy import deepcopy
import sqlite3
import sys

from .. import runs
from ..recognition.provenance import methodology as _methodology
from ..visual.adapters import digest
from ._metrics import measure
from ._verify import STATUS, verify
from ._compare import compare

__all__ = ["capture", "compare"]

_LIMITS = [
    "Private development on numbered gallery positions. Rights and line eligibility unverified.",
    "Capture describes the summarizer. Missing producer versions remain unknown.",
    "Integrity checks use saved data. No original evidence, prior source files or weights verified.",
    "Open cells remain in coverage. Queue counts measure potential work, not minutes or reviews.",
    "Earlier readings are exposed and may address different questions. No independent accuracy claim.",
]


def _source(draft):
    request, model, similarity = draft["request"], draft["model"], draft["similarity"]
    previous = draft["previous"]
    return dict(
        version=draft["version"], draft_sha256=digest(draft),
        automatic_sha256=draft["automatic_sha256"],
        previous_sha256=None if previous is None else digest(previous),
        input_sha256=digest(request["galleries"]), questions_sha256=digest(request["definitions"]),
        request_sha256=request["request_sha256"], plan_sha256=draft["analysis"]["plan_sha256"],
        similarity_sha256=digest([similarity["version"], similarity["scope"]]),
        model={k: model.get(k) for k in ("source", "revision", "sha256")},
        model_metadata_sha256=digest(model), settings=model.get("settings"), runtime=model.get("runtime"),
        producer_software_version=draft.get("producer", {}).get("software_version"),
        producer_methodology=draft.get("producer", {}).get("methodology"))


def capture(draft):
    """Return a deterministic, checksummed baseline for a parsed recognition draft."""
    try:
        history = verify(draft)
        metrics, exposed = measure(draft)
        context = dict(software_version=runs.software_version(), methodology=_methodology(),
                       runtime=dict(python=".".join(map(str, sys.version_info[:3])),
                                    implementation=sys.implementation.name, sqlite=sqlite3.sqlite_version))
        result = dict(version="recognition-baseline-v1", status=STATUS, capture=context,
                      source=deepcopy(_source(draft)), history=history, metrics=metrics, exposed=exposed,
                      limits=list(_LIMITS))
        return dict(result, baseline_sha256=digest(result))
    except (KeyError, AttributeError, TypeError, IndexError, OverflowError) as exc:
        raise ValueError("Malformed recognition draft or incomplete capture context") from exc
