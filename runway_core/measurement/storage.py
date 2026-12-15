"""Operator history. Snapshot IDs belong to a separate namespace from observation IDs."""

from hashlib import sha256
import json
from pathlib import Path

from research import benchmark, metrics

from ..dependencies import measurement, observation
from ..observations.storage import atomic, dump, one, rows, text, token


def method_versions():
    """Fingerprint the procedures loaded by this build, independently by task.

    Parent methods are checked along the snapshot chain. A changed audit
    scorer must not invalidate counts, rosters or the frozen predictions.
    Input rule and model/run versions are data pins, not a checkout-wide
    digest of unrelated CLI, inspection and visual code.
    """
    folder = Path(__file__).resolve().parent

    def version(path):
        return "/" + path.stem + "-sha256:" + sha256(path.read_bytes()).hexdigest()

    base = "measurement-v2"
    values = folder.parent / "values"
    population = version(folder / "roster.py") + version(folder / "units.py") + version(values / "catalog.py")
    answers = version(values / "formats.py") + version(values / "validation.py")
    counts = version(folder / "counts.py") + version(Path(metrics.__file__)) + answers
    benchmark_version = version(Path(benchmark.__file__))
    review = version(folder / "review.py") + version(folder / "procedures.py") + benchmark_version
    interpretation = version(values / "interpretation.py")
    permissions = version(folder.parent / "evidence" / "rights.py")
    scoring = (version(folder / "audit.py") + version(folder / "scoring.py")
               + version(values / "comparison.py") + benchmark_version)
    return dict(roster=base + population, measurement=base + counts, split=base + review,
                predictions=base + counts + review + interpretation + permissions,
                audit=base + counts + scoring + interpretation)


METHODS = method_versions()
KINDS = tuple(METHODS)


def _reading_ids(kind, data):
    """Exact historical inputs, even when a draft has since been revised."""
    if kind == "roster":
        return [cell["independence_revision"] for cell in data["slots"] if "independence_revision" in cell]
    if kind == "audit":
        cells = data["inputs"]["references"] + data["inputs"]["reviews"]
    elif kind in ("measurement", "predictions"):
        cells = data["inputs"]
    else:
        cells = ()
    return [cell["revision_id"] for cell in cells if cell["revision_id"] is not None]


def _versions(db, event_id, kind, payload):
    """Pin only sources used for this population or count, including prior reviews.

    Intake can fill a formerly unknown version without changing a match.
    Review snapshots already carry their own versioned view registry.
    """
    sources = {a["source_id"] for cell in payload.get("inputs", ()) for a in cell["assessments"]}
    revisions = _reading_ids(kind, payload)
    # Stay below SQLite's historical parameter limit even for a large roster.
    for start in range(0, len(revisions), 500):
        block = revisions[start:start + 500]
        markers = ",".join("?" for _ in block)
        links = db.execute(f"""WITH RECURSIVE inputs(id) AS (
            SELECT revision_id FROM obs_revisions WHERE event_id=? AND revision_id IN ({markers})
            UNION SELECT d.input_id FROM inputs i JOIN obs_dependencies d ON i.id=d.revision_id
        ) SELECT s.source_id FROM inputs i JOIN obs_evidence e ON i.id=e.revision_id
            JOIN evidence_views v USING(event_id,view_id,capture_id)
            JOIN evidence_slots s USING(event_id,slot_id,capture_id)
          UNION SELECT c.source_id FROM inputs i JOIN obs_claims c ON i.id=c.revision_id""",
                           (event_id, *block))
        sources.update(row[0] for row in links)
    return {key: version for key, version in db.execute(
        "SELECT source_id,version FROM evidence_sources WHERE event_id=?", (event_id,)) if key in sources}


def append(db, event_id, kind, name, previous, parent, author, reason, payload):
    text(event_id, kind, name, author, reason)
    if kind not in KINDS:
        raise ValueError("Unknown snapshot kind")
    if parent is not None:
        token(parent)
    if previous is not None:
        token(previous)
    head = db.execute("""SELECT max(revision) FROM measurement_snapshots
                         WHERE event_id=? AND kind=? AND name=?""", (event_id, kind, name)).fetchone()[0]
    if head != previous:
        raise ValueError("Pin the latest snapshot in previous, even if stale")
    # Store provenance in the same immutable record. The calculation payload
    # exposed by detail()/require() still equals the corresponding preview.
    if kind in ("roster", "measurement"):
        payload = dict(payload, _source_versions=_versions(db, event_id, kind, payload))
    data = dump(payload)
    if json.loads(data) != payload:
        raise ValueError("Expected a JSON-compatible snapshot")
    return db.execute("""INSERT INTO measurement_snapshots
        (event_id,kind,name,previous,parent,author,reason,method,payload) VALUES (?,?,?,?,?,?,?,?,?)""",
                      (event_id, kind, name, previous, parent, author, reason, METHODS[kind], data)).lastrowid


def _get(db, event_id, revision):
    text(event_id)
    token(revision)
    item = one(db, """SELECT s.*,n.revision AS superseded_by FROM measurement_snapshots s
        LEFT JOIN measurement_snapshots n ON n.previous=s.revision
        WHERE s.event_id=? AND s.revision=?""", (event_id, revision), "Unknown snapshot in this event")
    item["pin"] = measurement(event_id, revision, kind=item["kind"])
    item["parent_pin"] = None
    item["payload"] = json.loads(item["payload"])
    if item["kind"] in ("roster", "measurement"):
        item["source_versions"] = item["payload"].pop("_source_versions", None)
    return item


def _check(db, event_id, item):
    from .roster import roster_changes
    from .counts import inputs
    from .review import review_changes

    reasons = []
    if item["superseded_by"] is not None:
        reasons.append("superseded")
    if item["method"] != METHODS[item["kind"]]:
        reasons.append("method")
    elif item["kind"] in ("roster", "measurement"):
        if item["source_versions"] != _versions(db, event_id, item["kind"], item["payload"]):
            reasons.append("source_version")
    if item["kind"] == "roster":
        # Never feed an older payload format to a replacement procedure.
        if "method" not in reasons:
            reasons += roster_changes(db, event_id, item["payload"])
        return reasons
    parent = _get(db, event_id, item["parent"])
    item["parent_pin"] = parent["pin"]
    upstream = _check(db, event_id, parent)
    if upstream or "method" in reasons:
        return reasons + ["parent." + cause for cause in upstream]
    if item["kind"] == "measurement":
        if item["payload"]["inputs"] != inputs(db, event_id, parent["payload"]):
            reasons.append("readings_or_coverage")
    else:
        reasons += review_changes(db, event_id, item, parent)
    return reasons


@atomic
def detail(db, event_id, revision):
    """Return the original snapshot and its live validity, including upstream changes."""
    item = _get(db, event_id, revision)
    item["invalid"] = _check(db, event_id, item)
    item["current"] = not item["invalid"]
    item["observation_pins"] = [observation(event_id, key)
                                for key in _reading_ids(item["kind"], item["payload"])]
    return item


def require(db, event_id, revision, kind):
    item = detail(db, event_id, revision)
    if item["kind"] != kind or not item["current"]:
        raise ValueError(f"Expected a current {kind} snapshot. Invalid reasons {item['invalid']}")
    return item["payload"]


@atomic
def history(db, event_id, *, kind=None, name=None):
    """List event snapshots in revision order with current or stale status."""
    text(event_id)
    if kind is not None and kind not in KINDS:
        raise ValueError("Unknown snapshot kind")
    if name is not None:
        text(name)
    items = rows(db, """SELECT revision FROM measurement_snapshots WHERE event_id=?
        AND (? IS NULL OR kind=?) AND (? IS NULL OR name=?) ORDER BY revision""",
                 (event_id, kind, kind, name, name))
    for item in items:
        item.update(detail(db, event_id, item["revision"]))
        del item["payload"]
    return items
