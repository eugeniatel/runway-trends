"""Offline analysis runs identified by the SHA-256 of the declared plan.

Example start manifest (use stable versions or content digests)

    {"collection":"fixture", "scope":"visibility", "input_version":"input-1",
     "software_version":"auto", "method_version":"Edition 5",
     "sources":{"catalog":"v1"}, "models":{}, "settings":{},
     "steps":["intake","match","observe"]}

Use "auto" to pin the local Python and SQL sources and runtime, or provide
a build identifier. Pin inputs, methodology, sources and models explicitly.
Use perform() or resume() to commit SQLite writes with their checkpoints. CLI
checkpoint and resume register supplied JSON results, never execute external
actions. Keep network, filesystem and other nontransactional effects separate.
"""

from argparse import RawDescriptionHelpFormatter
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import sys


def software_version():
    """Fingerprint the running toolkit without assuming a Git checkout or reading any data."""
    root = Path(__file__).resolve().parents[1]
    files = [root / name for name in ("runway.py", "label_search.py", "collect_vogue.py", "schema.sql")]
    files.extend((root / "runway_core").rglob("*.py"))
    files.extend((root / "migrations").glob("*.sql"))
    # Measurement, evaluation and family analysis import these at runtime.
    # Leave the casebook replays and research tests out of the build identity.
    # A minimal migration-only checkout can omit the analysis packages.
    for name in ("__init__.py", "benchmark.py", "metrics.py"):
        module = root / "research" / name
        if module.is_file():
            files.append(module)
    sources = {path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
               for path in files}
    digest = hashlib.sha256(_json(sources).encode()).hexdigest()
    python = ".".join(map(str, sys.version_info[:3]))
    return f"runway-sha256:{digest}/{sys.implementation.name}-{python}/sqlite-{sqlite3.sqlite_version}"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if json.loads(raw) != value:
        raise ValueError("Use JSON data with string object keys and arrays")
    return raw


def _parse(raw):
    def object_from_pairs(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return data
    value = json.loads(raw, object_pairs_hook=object_from_pairs)
    _json(value)  # Reject non-finite numbers before starting any work.
    return value


def _text(value):
    return isinstance(value, str) and value.strip() and "\0" not in value


def _manifest(data):
    fields = {"collection", "scope", "input_version", "software_version", "method_version"}
    required = fields | {"sources", "models", "settings", "steps"}
    if not isinstance(data, dict) or data.keys() != required:
        raise ValueError("Run manifest must contain exactly " + ", ".join(sorted(required)))
    if not all(_text(data[k]) for k in fields):
        raise ValueError("Collection, scope and versions require nonempty text")
    for key in ("sources", "models"):
        versions = data[key]
        if not isinstance(versions, dict) or not all(
                _text(k) and _text(v) for k, v in versions.items()):
            raise ValueError(f"{key} must map names to version strings")
    if not data["sources"] or not isinstance(data["settings"], dict):
        raise ValueError("Provide source versions and a JSON object of settings")
    steps = data["steps"]
    if (not isinstance(steps, list) or not steps or not all(map(_text, steps))
            or len(steps) != len(set(steps))):
        raise ValueError("Provide an ordered array of unique nonempty step names")
    return _json(data)


@contextmanager
def _transaction(db, *, write=True):
    # Own the transaction. A caller's outer rollback would erase checkpoints.
    if db.in_transaction:
        raise ValueError("Finish the existing transaction before using the run ledger")
    if db.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise ValueError("Enable SQLite foreign keys before using the run ledger")
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise


class _Cursor:
    """Expose results, not the connection or executescript's implicit commit."""

    def __init__(self, cursor):
        self._cursor = cursor
        self.description = cursor.description
        self.lastrowid = cursor.lastrowid

    @property
    def rowcount(self):
        return self._cursor.rowcount

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._cursor)

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchmany(self, *args):
        return self._cursor.fetchmany(*args)

    def fetchall(self):
        return self._cursor.fetchall()

    def close(self):
        self._cursor.close()


class _Work:
    """Connection subset for trusted callbacks. Nested contexts use savepoints."""

    def __init__(self, db):
        self._db = db

    @property
    def in_transaction(self):
        return self._db.in_transaction

    @property
    def row_factory(self):
        return self._db.row_factory

    def __enter__(self):
        self._db.execute("SAVEPOINT run_work")
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type:
            self._db.execute("ROLLBACK TO run_work")
        self._db.execute("RELEASE run_work")

    @staticmethod
    def _check(sql):
        # Expose only the statement families used by domain APIs, including
        # their nested savepoints. This is not a sandbox for untrusted SQL.
        prefix = sql.lstrip().upper()
        if not prefix.startswith(("SELECT", "WITH", "INSERT", "UPDATE", "DELETE", "REPLACE",
                                  "PRAGMA", "SAVEPOINT", "RELEASE", "ROLLBACK TO ")):
            raise ValueError("Run callbacks must leave transaction control to perform()")

    def execute(self, sql, parameters=()):
        self._check(sql)
        return _Cursor(self._db.execute(sql, parameters))

    def executemany(self, sql, parameters):
        self._check(sql)
        return _Cursor(self._db.executemany(sql, parameters))


def start(db, manifest):
    """Create or recover the run for exactly this versioned, ordered plan."""
    if isinstance(manifest, dict) and manifest.get("software_version") == "auto":
        manifest = dict(manifest, software_version=software_version())
    raw = _manifest(manifest)
    run_id = hashlib.sha256(raw.encode()).hexdigest()
    with _transaction(db):
        old = db.execute("SELECT manifest FROM analysis_runs WHERE run_id=?", (run_id,)).fetchone()
        if old is None:
            db.execute("INSERT INTO analysis_runs VALUES (?,?,?)", (run_id, raw, _now()))
        elif old[0] != raw:
            raise ValueError("Stored run manifest does not match its identifier")
    return run_id


def _status(db, run_id):
    row = db.execute("SELECT manifest, started_at FROM analysis_runs WHERE run_id=?",
                     (run_id,)).fetchone()
    if not row:
        raise ValueError("Unknown analysis run")
    raw, started = row
    if hashlib.sha256(raw.encode()).hexdigest() != run_id:
        raise ValueError("Run manifest does not match its identifier")
    manifest = json.loads(raw)
    completed, failed, history = {}, {}, []
    for step, kind, result, error, begin, end in db.execute("""
            SELECT step, kind, result_json, error, started_at, finished_at
            FROM analysis_events WHERE run_id=? ORDER BY event_no""", (run_id,)):
        history.append(dict(step=step, kind=kind, error=error, started_at=begin, finished_at=end))
        if kind == "completed":
            completed[step] = json.loads(result)
        elif kind == "failed":
            failed[step] = error
        else:
            failed.pop(step)
    reviews = [dict(revision=n, decision=d, reviewer=r, note=t, recorded_at=when)
               for n, d, r, t, when in db.execute("""
                   SELECT revision, decision, reviewer, note, recorded_at
                   FROM analysis_reviews WHERE run_id=? ORDER BY revision""", (run_id,))]
    remaining = [s for s in manifest["steps"] if s not in completed]
    return dict(run_id=run_id, manifest=manifest, started_at=started,
                status="failed" if failed else "in_progress" if remaining else "completed",
                completed_at=None if remaining else history[-1]["finished_at"],
                next_step=remaining[0] if remaining else None,
                pending=[s for s in remaining if s not in failed], failed=failed,
                completed=completed, history=history, reviews=reviews,
                review_status=reviews[-1]["decision"] if reviews else "unreviewed")


def status(db, run_id):
    """Read a consistent snapshot of the plan, checkpoints and review history."""
    with _transaction(db, write=False):
        return _status(db, run_id)


def _event(db, run_id, step, kind, started, result=None, error=None):
    db.execute("""INSERT INTO analysis_events
        (run_id, step, kind, result_json, error, started_at, finished_at)
        VALUES (?,?,?,?,?,?,?)""", (run_id, step, kind, result, error, started, _now()))


def perform(db, run_id, step, callback):
    """Run callback(work) once, atomically. Return cached JSON on repeated calls.

    Use only the supplied handle for trusted local SQL. It supports execute,
    executemany, result cursors and nested 'with work:' blocks or savepoints.
    Start statements with a SQL keyword. Do not commit, roll back, run scripts
    or issue other transaction control. Exceptions record a failed attempt.
    Abrupt termination leaves the step pending without committing partial work.
    """
    with _transaction(db):
        state = _status(db, run_id)
        if step in state["completed"]:
            return state["completed"][step]
        if step in state["failed"]:
            raise ValueError("Retry the failed step first")
        if not _text(step) or state["next_step"] != step:
            raise ValueError("Step is not next in the work plan")
        version = state["manifest"]["software_version"]
        if version.startswith("runway-sha256:") and version != software_version():
            raise ValueError("Software changed. Restore the pinned build or start a new run.")
        started = _now()
        db.execute("SAVEPOINT run_checkpoint")
        try:
            raw = _json(callback(_Work(db)))
        except Exception as exc:
            # A missing/damaged savepoint must abort the whole transaction.
            db.execute("ROLLBACK TO run_checkpoint")
            db.execute("RELEASE run_checkpoint")
            failure = exc
            _event(db, run_id, step, "failed", started, error=f"{type(exc).__name__}: {exc}")
        else:
            db.execute("RELEASE run_checkpoint")
            _event(db, run_id, step, "completed", started, result=raw)
            return json.loads(raw)
    # Propagate the callback error after committing the failed-attempt record.
    raise failure


def checkpoint(db, run_id, step, result):
    """Register an existing result, rejecting a conflicting replay."""
    stored = perform(db, run_id, step, lambda work: result)
    if _json(stored) != _json(result):
        raise ValueError("Conflicting result for a completed step")


def fail(db, run_id, step, error):
    if not _text(error):
        raise ValueError("Record a reason for failure")
    with _transaction(db):
        state = _status(db, run_id)
        if state["failed"].get(step) == error:
            return
        if state["next_step"] != step or step not in state["pending"]:
            raise ValueError("Only the next pending step can fail")
        _event(db, run_id, step, "failed", _now(), error=error)


def retry(db, run_id, step):
    """Requeue a failed step without deleting its previous attempts."""
    with _transaction(db):
        if step not in _status(db, run_id)["failed"]:
            raise ValueError("Only failed steps can be retried")
        _event(db, run_id, step, "retry", _now())


def resume(db, run_id, callbacks):
    """Process remaining steps in plan order, committing one step at a time."""
    state = status(db, run_id)
    if state["failed"]:
        raise ValueError("Retry the failed step before resuming")
    if (not isinstance(callbacks, dict)
            or not set(state["pending"]) <= callbacks.keys() <= set(state["manifest"]["steps"])
            or not all(callable(callbacks[step]) for step in state["pending"])):
        raise ValueError("Supply a callback for each pending step and no unknown steps")
    for step in state["pending"]:
        perform(db, run_id, step, callbacks[step])
    return status(db, run_id)


def review(db, run_id, decision, reviewer, note, based_on):
    """Record a named run-level review without promoting any underlying data."""
    if decision not in ("reviewed", "changes_requested") or not _text(reviewer) or not _text(note):
        raise ValueError("Provide a decision, reviewer and note")
    with _transaction(db):
        state = _status(db, run_id)
        if state["status"] != "completed":
            raise ValueError("Only completed runs can be reviewed")
        if type(based_on) is not int or len(state["reviews"]) != based_on:
            raise ValueError("Run review changed. Check status and reconcile first.")
        db.execute("INSERT INTO analysis_reviews VALUES (?,?,?,?,?,?)",
                   (run_id, based_on + 1, decision, reviewer, note, _now()))


def add_parser(commands):
    parser = commands.add_parser("run", help="Manage reproducible analysis runs",
                                 description=__doc__, formatter_class=RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="run_action", required=True)
    actions.add_parser("start", help="Create or recover a run").add_argument("manifest", type=Path)
    descriptions = dict(status="Inspect the plan, attempts, results and reviews",
                        checkpoint="Register a JSON result for the next step",
                        fail="Record a failed attempt and its reason",
                        retry="Return a failed step to pending",
                        resume="Register pending results from a JSON file in plan order",
                        review="Record a named review of a completed run")
    for action, description in descriptions.items():
        sub = actions.add_parser(action, help=description)
        sub.add_argument("run_id")
        if action in ("checkpoint", "fail", "retry"):
            sub.add_argument("step")
        if action == "checkpoint":
            sub.add_argument("result", help="JSON result")
        elif action == "fail":
            sub.add_argument("error")
        elif action == "resume":
            sub.add_argument("results", type=Path, help="JSON file mapping pending steps to results")
        elif action == "review":
            sub.add_argument("--decision", required=True, choices=["reviewed", "changes_requested"])
            sub.add_argument("--by", required=True)
            sub.add_argument("--note", required=True)
            sub.add_argument("--based-on", required=True, type=int, help="Latest review revision, initially 0")


def execute(db, args):
    action = args.run_action
    if action == "start":
        run_id = start(db, _parse(args.manifest.read_text(encoding="utf-8")))
    else:
        run_id = args.run_id
    if action == "checkpoint":
        checkpoint(db, run_id, args.step, _parse(args.result))
    elif action == "fail":
        fail(db, run_id, args.step, args.error)
    elif action == "retry":
        retry(db, run_id, args.step)
    elif action == "review":
        review(db, run_id, args.decision, args.by, args.note, args.based_on)
    elif action == "resume":
        results = _parse(args.results.read_text(encoding="utf-8"))
        state = status(db, run_id)
        if state["failed"]:
            raise ValueError("Retry the failed step before resuming")
        if (not isinstance(results, dict) or not set(state["pending"]) <= results.keys()
                <= set(state["manifest"]["steps"])):
            raise ValueError("Supply results for all pending steps and no unknown steps")
        for step in state["manifest"]["steps"]:
            if step in results:
                checkpoint(db, run_id, step, results[step])
    return status(db, run_id)
