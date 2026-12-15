-- D45/D180. Observation-ledger pins remain in obs_dependencies. Other
-- namespaces have their own foreign keys, sharing the same role/position
-- sequence. Close both sets with the immutable obs_results row.
CREATE TABLE result_dependencies (
    event_id TEXT NOT NULL, revision_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('support','challenge','reference')),
    position INTEGER NOT NULL CHECK(position>=0),
    namespace TEXT NOT NULL, kind TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision>0),
    snapshot_name TEXT, order_id TEXT, view_id TEXT, match_revision INTEGER, target_id TEXT,
    context TEXT,
    PRIMARY KEY(revision_id,role,position),
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id),
    FOREIGN KEY(revision_id) REFERENCES obs_results(revision_id) DEFERRABLE INITIALLY DEFERRED,
    FOREIGN KEY(event_id,kind,snapshot_name,revision)
        REFERENCES measurement_snapshots(event_id,kind,name,revision),
    FOREIGN KEY(event_id,order_id,revision) REFERENCES evidence_orders(event_id,order_id,revision),
    FOREIGN KEY(event_id,view_id,match_revision)
        REFERENCES evidence_reviews(event_id,view_id,match_revision),
    FOREIGN KEY(event_id,target_id,view_id,revision)
        REFERENCES evidence_assessments(event_id,target_id,view_id,revision),
    CHECK ((namespace='measurement' AND snapshot_name IS NOT NULL AND context IS NULL
          AND order_id IS NULL AND view_id IS NULL AND match_revision IS NULL AND target_id IS NULL)
        OR (namespace='evidence' AND snapshot_name IS NULL AND context IS NOT NULL AND (
            (kind='order' AND order_id IS NOT NULL AND view_id IS NULL
                AND match_revision IS NULL AND target_id IS NULL)
            OR (order_id IS NULL AND view_id IS NOT NULL AND match_revision IS NOT NULL AND (
                (kind='match' AND match_revision=revision AND target_id IS NULL)
                OR (kind='assessment' AND target_id IS NOT NULL))))))
) WITHOUT ROWID;
CREATE UNIQUE INDEX result_pin_once ON result_dependencies(
    revision_id,namespace,kind,revision,ifnull(order_id,''),ifnull(view_id,''),ifnull(target_id,'')
);
CREATE INDEX result_by_event ON result_dependencies(event_id,revision_id);
CREATE TRIGGER result_guard BEFORE INSERT ON result_dependencies
BEGIN
    SELECT RAISE(ABORT,'Expected an open derived result') WHERE NOT EXISTS (
        SELECT 1 FROM obs_revisions WHERE revision_id=NEW.revision_id AND event_id=NEW.event_id
            AND kind IN ('measurement','transformation','finding'))
        OR EXISTS (SELECT 1 FROM obs_results WHERE revision_id=NEW.revision_id);
    SELECT RAISE(ABORT,'Existing result input') WHERE EXISTS (
        SELECT 1 FROM obs_dependencies WHERE revision_id=NEW.revision_id
            AND role=NEW.role AND position=NEW.position)
        OR EXISTS (SELECT 1 FROM result_dependencies WHERE revision_id=NEW.revision_id AND (
            (role=NEW.role AND position=NEW.position)
            OR (namespace=NEW.namespace AND kind=NEW.kind AND revision=NEW.revision
                AND order_id IS NEW.order_id AND view_id IS NEW.view_id AND target_id IS NEW.target_id)));
END;
CREATE TRIGGER result_position_guard BEFORE INSERT ON obs_dependencies
WHEN EXISTS (SELECT 1 FROM result_dependencies WHERE revision_id=NEW.revision_id
             AND role=NEW.role AND position=NEW.position)
BEGIN SELECT RAISE(ABORT,'Existing result input'); END;
CREATE TRIGGER result_dependencies_no_update BEFORE UPDATE ON result_dependencies
BEGIN SELECT RAISE(ABORT,'Immutable result input'); END;
CREATE TRIGGER result_dependencies_no_delete BEFORE DELETE ON result_dependencies
BEGIN SELECT RAISE(ABORT,'Immutable result input'); END;
