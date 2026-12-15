-- Run identity covers the ordered work plan and every declared input/version.
-- Keep it independent of legacy shows so partial and new events can be analyzed.
CREATE TABLE analysis_runs (
    run_id TEXT NOT NULL PRIMARY KEY CHECK(length(run_id) = 64),
    manifest TEXT NOT NULL,
    started_at TEXT NOT NULL
);

-- No committed "running" flag to strand after a crash. The database writes for
-- one step and its completion event commit together. Failures survive retries.
CREATE TABLE analysis_events (
    event_no INTEGER PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES analysis_runs(run_id),
    step TEXT NOT NULL CHECK(length(trim(step)) > 0),
    kind TEXT NOT NULL CHECK(kind IN ('completed', 'failed', 'retry')),
    result_json TEXT,
    error TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT NOT NULL,
    CHECK((kind = 'completed') = (result_json IS NOT NULL)),
    CHECK((kind = 'failed') = (error IS NOT NULL))
);
CREATE INDEX analysis_history ON analysis_events(run_id, event_no);
CREATE UNIQUE INDEX analysis_completed_once ON analysis_events(run_id, step)
    WHERE kind = 'completed';

-- A run review never changes the origin or review state of an inventory.
CREATE TABLE analysis_reviews (
    run_id TEXT NOT NULL REFERENCES analysis_runs(run_id),
    revision INTEGER NOT NULL CHECK(revision > 0),
    decision TEXT NOT NULL CHECK(decision IN ('reviewed', 'changes_requested')),
    reviewer TEXT NOT NULL CHECK(length(trim(reviewer)) > 0),
    note TEXT NOT NULL CHECK(length(trim(note)) > 0),
    recorded_at TEXT NOT NULL,
    PRIMARY KEY(run_id, revision)
);

CREATE TRIGGER analysis_runs_no_update BEFORE UPDATE ON analysis_runs
BEGIN SELECT RAISE(ABORT, 'Immutable analysis run'); END;
CREATE TRIGGER analysis_runs_no_delete BEFORE DELETE ON analysis_runs
BEGIN SELECT RAISE(ABORT, 'Immutable analysis run'); END;
CREATE TRIGGER analysis_events_no_update BEFORE UPDATE ON analysis_events
BEGIN SELECT RAISE(ABORT, 'Immutable analysis event'); END;
CREATE TRIGGER analysis_events_no_delete BEFORE DELETE ON analysis_events
BEGIN SELECT RAISE(ABORT, 'Immutable analysis event'); END;
CREATE TRIGGER analysis_reviews_no_update BEFORE UPDATE ON analysis_reviews
BEGIN SELECT RAISE(ABORT, 'Immutable run review'); END;
CREATE TRIGGER analysis_reviews_no_delete BEFORE DELETE ON analysis_reviews
BEGIN SELECT RAISE(ABORT, 'Immutable run review'); END;

-- REPLACE can bypass delete triggers when recursive_triggers is disabled.
CREATE TRIGGER analysis_runs_no_replace BEFORE INSERT ON analysis_runs
WHEN EXISTS (SELECT 1 FROM analysis_runs WHERE run_id = NEW.run_id)
BEGIN SELECT RAISE(ABORT, 'Immutable analysis run'); END;
CREATE TRIGGER analysis_events_no_replace BEFORE INSERT ON analysis_events
WHEN EXISTS (SELECT 1 FROM analysis_events WHERE event_no = NEW.event_no)
  OR EXISTS (SELECT 1 FROM analysis_events
             WHERE run_id = NEW.run_id AND step = NEW.step AND kind = 'completed')
BEGIN SELECT RAISE(ABORT, 'Immutable analysis event'); END;
CREATE TRIGGER analysis_reviews_no_replace BEFORE INSERT ON analysis_reviews
WHEN EXISTS (SELECT 1 FROM analysis_reviews
             WHERE run_id = NEW.run_id AND revision = NEW.revision)
BEGIN SELECT RAISE(ABORT, 'Immutable run review'); END;
