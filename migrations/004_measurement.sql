-- D42/D44/D45. One immutable JSON snapshot per revision, including empty
-- populations and unobserved opportunities. No artificial obs_results inputs
-- or numeric estimates are needed. Membership and dependency pins travel
-- together. All validity checks are live in runway_core.measurement.detail.
CREATE TABLE measurement_snapshots (
    revision INTEGER PRIMARY KEY CHECK (revision > 0),
    event_id TEXT NOT NULL REFERENCES evidence_events(event_id),
    kind TEXT NOT NULL CHECK(kind IN ('roster','measurement','split','predictions','audit')),
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    previous INTEGER UNIQUE,
    parent INTEGER,
    author TEXT NOT NULL,
    reason TEXT NOT NULL,
    method TEXT NOT NULL,
    payload TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (event_id,revision),
    UNIQUE (event_id,kind,name,revision),
    FOREIGN KEY (event_id,kind,name,previous)
        REFERENCES measurement_snapshots(event_id,kind,name,revision),
    FOREIGN KEY (event_id,parent) REFERENCES measurement_snapshots(event_id,revision),
    CHECK (previous < revision AND parent < revision),
    CHECK ((parent IS NULL) = (kind='roster')),
    CHECK (kind <> 'predictions' OR previous IS NULL)
);
CREATE UNIQUE INDEX measurement_first ON measurement_snapshots(event_id,kind,name)
    WHERE previous IS NULL;
CREATE TRIGGER measurement_guard BEFORE INSERT ON measurement_snapshots
BEGIN
    SELECT RAISE(ABORT,'Existing measurement snapshot') WHERE EXISTS (
        SELECT 1 FROM measurement_snapshots WHERE revision=NEW.revision OR previous=NEW.previous
        OR (NEW.previous IS NULL AND previous IS NULL AND event_id=NEW.event_id
            AND kind=NEW.kind AND name=NEW.name));
    SELECT RAISE(ABORT,'Invalid measurement parent') WHERE NEW.parent IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM measurement_snapshots WHERE event_id=NEW.event_id AND revision=NEW.parent
        AND kind=CASE NEW.kind WHEN 'predictions' THEN 'split'
            WHEN 'audit' THEN 'predictions' ELSE 'roster' END);
END;
CREATE TRIGGER measurement_no_update BEFORE UPDATE ON measurement_snapshots
BEGIN SELECT RAISE(ABORT,'Immutable measurement snapshot'); END;
CREATE TRIGGER measurement_no_delete BEFORE DELETE ON measurement_snapshots
BEGIN SELECT RAISE(ABORT,'Immutable measurement snapshot'); END;
