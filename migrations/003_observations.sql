-- Event-local identifiers name structural anchors, never positive assessments.
-- A visible form, a region and an unattached component can exist without an item.
CREATE TABLE obs_entities (
    event_id TEXT NOT NULL,
    appearance_id TEXT NOT NULL,
    entity_id TEXT NOT NULL CHECK (length(trim(entity_id)) > 0),
    kind TEXT NOT NULL CHECK (kind IN (
        'appearance','subject','physical_item','visible_form','component','layer','region','relationship'
    )),
    label TEXT NOT NULL CHECK (length(trim(label)) > 0),
    subject_id TEXT,
    parent_id TEXT,
    PRIMARY KEY (event_id, entity_id),
    UNIQUE (event_id, appearance_id, entity_id),
    FOREIGN KEY (event_id, appearance_id) REFERENCES evidence_appearances(event_id, appearance_id),
    FOREIGN KEY (event_id, appearance_id, subject_id) REFERENCES obs_entities(event_id, appearance_id, entity_id),
    FOREIGN KEY (event_id, appearance_id, parent_id) REFERENCES obs_entities(event_id, appearance_id, entity_id),
    CHECK ((subject_id IS NULL) = (kind IN ('subject','appearance'))),
    CHECK (subject_id <> entity_id AND parent_id <> entity_id),
    CHECK (parent_id IS NULL OR kind IN ('visible_form','component','layer','region'))
);
-- One reconciled wearer per appearance, independent of each capture's local
-- subject ID. Other wearers in a frame have their own appearance and view.
CREATE UNIQUE INDEX obs_one_subject ON obs_entities(event_id, appearance_id) WHERE kind='subject';
CREATE UNIQUE INDEX obs_one_appearance ON obs_entities(event_id, appearance_id) WHERE kind='appearance';

CREATE TRIGGER obs_check_owner BEFORE INSERT ON obs_entities
WHEN NEW.subject_id IS NOT NULL
BEGIN
    SELECT RAISE(ABORT, 'Expected a subject in this appearance')
    WHERE NOT EXISTS (SELECT 1 FROM obs_entities
        WHERE event_id=NEW.event_id AND appearance_id=NEW.appearance_id
          AND entity_id=NEW.subject_id AND kind='subject');
    SELECT RAISE(ABORT, 'Invalid parent or different subject')
    WHERE NEW.parent_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM obs_entities
        WHERE event_id=NEW.event_id AND appearance_id=NEW.appearance_id
          AND entity_id=NEW.parent_id AND subject_id=NEW.subject_id AND kind<>'relationship');
END;

-- Ordered endpoints for directed questions. A symmetric pair has a canonical
-- ordering. Additional participants belong to one arrangement (D135).
CREATE TABLE obs_participants (
    event_id TEXT NOT NULL, appearance_id TEXT NOT NULL,
    relationship_id TEXT NOT NULL, position INTEGER NOT NULL CHECK(position>=0),
    entity_id TEXT NOT NULL,
    PRIMARY KEY (event_id, relationship_id, position),
    UNIQUE (event_id, relationship_id, entity_id),
    FOREIGN KEY (event_id, appearance_id, relationship_id) REFERENCES obs_entities(event_id, appearance_id, entity_id),
    FOREIGN KEY (event_id, appearance_id, entity_id) REFERENCES obs_entities(event_id, appearance_id, entity_id),
    CHECK (entity_id <> relationship_id)
);
CREATE TABLE obs_relationships (
    event_id TEXT NOT NULL, relationship_id TEXT NOT NULL,
    predicate TEXT NOT NULL, endpoints TEXT NOT NULL,
    PRIMARY KEY (event_id, relationship_id),
    UNIQUE (event_id, predicate, endpoints),
    FOREIGN KEY (event_id, relationship_id) REFERENCES obs_entities(event_id, entity_id)
);

CREATE TABLE obs_families (
    event_id TEXT NOT NULL REFERENCES evidence_events(event_id),
    family_id TEXT NOT NULL, level TEXT NOT NULL CHECK(level IN ('family','base_design','variant')),
    scope TEXT NOT NULL, principle TEXT NOT NULL, parent_id TEXT,
    PRIMARY KEY(event_id, family_id),
    FOREIGN KEY(event_id, parent_id) REFERENCES obs_families(event_id, family_id),
    CHECK(parent_id <> family_id)
);

-- D45. Definitions are versioned operational extracts, subordinate to the
-- written register. Preserve the exact extract and source references used.
CREATE TABLE obs_rules (
    rule_revision INTEGER PRIMARY KEY,
    feature_id TEXT NOT NULL, methodology TEXT NOT NULL, definition TEXT NOT NULL,
    previous INTEGER UNIQUE, author TEXT NOT NULL, reason TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE (feature_id, rule_revision),
    FOREIGN KEY (feature_id, previous) REFERENCES obs_rules(feature_id, rule_revision),
    CHECK (previous < rule_revision)
);
CREATE UNIQUE INDEX obs_first_rule ON obs_rules(feature_id) WHERE previous IS NULL;

-- Every reading, source claim and downstream result gets a stable revision
-- token. A stream is the canonical JSON tuple of the dimensions that identify
-- the question, including basis and review path. No nullable unique keys.
CREATE TABLE obs_revisions (
    revision_id INTEGER PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES evidence_events(event_id),
    kind TEXT NOT NULL CHECK(kind IN ('observation','claim','measurement','transformation','finding')),
    stream TEXT NOT NULL,
    object_id TEXT NOT NULL,
    previous INTEGER UNIQUE,
    author TEXT NOT NULL, origin TEXT NOT NULL CHECK(origin IN ('human','machine','software','unspecified')),
    method TEXT NOT NULL, methodology TEXT NOT NULL, reason TEXT NOT NULL,
    run_id TEXT REFERENCES analysis_runs(run_id),
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(event_id, revision_id),
    UNIQUE(event_id, kind, stream, revision_id),
    FOREIGN KEY(event_id, kind, stream, previous) REFERENCES obs_revisions(event_id, kind, stream, revision_id),
    CHECK(previous < revision_id)
);
CREATE UNIQUE INDEX obs_first_revision ON obs_revisions(event_id,kind,stream) WHERE previous IS NULL;
CREATE INDEX obs_objects ON obs_revisions(event_id,kind,object_id);

CREATE TABLE obs_readings (
    event_id TEXT NOT NULL, revision_id INTEGER PRIMARY KEY,
    appearance_id TEXT NOT NULL, entity_id TEXT NOT NULL,
    feature_id TEXT NOT NULL, rule_revision INTEGER NOT NULL,
    region TEXT NOT NULL, side TEXT NOT NULL CHECK(side IN ('left','right','both','central','unspecified')),
    state_id TEXT, family_id TEXT,
    qualifier TEXT NOT NULL, basis TEXT NOT NULL CHECK(basis IN ('visual','claim')),
    stage TEXT NOT NULL CHECK(stage IN ('draft','assisted','blind','adjudication')),
    unproposed INTEGER NOT NULL CHECK(unproposed IN (0,1)),
    status TEXT NOT NULL CHECK(status IN ('present','absent','indeterminate','not_observable',
                                         'not_examined','not_applicable','conflicting')),
    value TEXT, alternatives TEXT NOT NULL, missing TEXT, uncertainty TEXT,
    negative_coverage TEXT, evidence_count INTEGER NOT NULL CHECK(evidence_count>=0),
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id),
    FOREIGN KEY(event_id,appearance_id,entity_id) REFERENCES obs_entities(event_id,appearance_id,entity_id),
    FOREIGN KEY(event_id,appearance_id,state_id) REFERENCES evidence_states(event_id,appearance_id,state_id),
    FOREIGN KEY(event_id,family_id) REFERENCES obs_families(event_id,family_id),
    FOREIGN KEY(feature_id,rule_revision) REFERENCES obs_rules(feature_id,rule_revision),
    CHECK((feature_id='family_membership') = (family_id IS NOT NULL)),
    CHECK(stage <> 'blind' OR basis='visual'),
    CHECK(unproposed=0 OR stage='assisted'),
    CHECK((status='absent') = (negative_coverage IS NOT NULL)),
    CHECK(length(trim(negative_coverage))>0)
);
CREATE INDEX obs_reading_lookup ON obs_readings(event_id,appearance_id,entity_id,feature_id,stage);

CREATE TABLE obs_claims (
    event_id TEXT NOT NULL, revision_id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL CHECK(scope IN ('collection','appearance','entity')),
    appearance_id TEXT, entity_id TEXT,
    source_id TEXT NOT NULL, locator TEXT NOT NULL, statement TEXT NOT NULL,
    region TEXT, side TEXT CHECK(side IN ('left','right','both','central')), state_id TEXT,
    FOREIGN KEY(event_id,source_id) REFERENCES evidence_sources(event_id,source_id),
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id),
    FOREIGN KEY(event_id,appearance_id) REFERENCES evidence_appearances(event_id,appearance_id),
    FOREIGN KEY(event_id,appearance_id,entity_id) REFERENCES obs_entities(event_id,appearance_id,entity_id),
    FOREIGN KEY(event_id,appearance_id,state_id) REFERENCES evidence_states(event_id,appearance_id,state_id),
    CHECK((scope='collection') = (appearance_id IS NULL)),
    CHECK(scope<>'collection' OR state_id IS NULL),
    CHECK((scope='entity') = (entity_id IS NOT NULL))
);

CREATE TABLE obs_blind_views (
    token TEXT PRIMARY KEY NOT NULL, reviewer TEXT NOT NULL,
    event_id TEXT NOT NULL, appearance_id TEXT NOT NULL, view_id TEXT NOT NULL,
    match_revision INTEGER NOT NULL, capture_id TEXT NOT NULL,
    issued_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    UNIQUE(event_id,appearance_id,reviewer,view_id,match_revision),
    FOREIGN KEY(event_id,appearance_id) REFERENCES evidence_appearances(event_id,appearance_id),
    FOREIGN KEY(event_id,view_id,match_revision) REFERENCES evidence_reviews(event_id,view_id,match_revision)
);

CREATE TABLE obs_evidence (
    event_id TEXT NOT NULL, revision_id INTEGER NOT NULL REFERENCES obs_readings(revision_id),
    view_id TEXT NOT NULL, match_revision INTEGER NOT NULL, capture_id TEXT NOT NULL,
    clue TEXT NOT NULL, visibility TEXT NOT NULL CHECK(visibility IN (
        'clear','partial','occluded','out_of_frame','insufficient_resolution',
        'motion_obscured','lighting_obscured','conflicting'
    )),
    role TEXT NOT NULL CHECK(role IN ('support','challenge','context')),
    side TEXT NOT NULL CHECK(side IN ('left','right','both','central','unspecified')),
    limitation TEXT, token TEXT REFERENCES obs_blind_views(token),
    PRIMARY KEY(revision_id,view_id,side,clue),
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id),
    FOREIGN KEY(event_id,view_id,match_revision) REFERENCES evidence_reviews(event_id,view_id,match_revision)
);
CREATE TRIGGER obs_require_match BEFORE INSERT ON obs_evidence
BEGIN
    SELECT RAISE(ABORT, 'Evidence set is complete')
    WHERE (SELECT count(*) FROM obs_evidence WHERE revision_id=NEW.revision_id)
        >= (SELECT evidence_count FROM obs_readings WHERE revision_id=NEW.revision_id);
    SELECT RAISE(ABORT, 'Stale or mismatched visual evidence')
    WHERE NOT EXISTS (
        SELECT 1 FROM obs_readings r JOIN evidence_current_matches m
          ON r.event_id=m.event_id AND r.appearance_id=m.appearance_id
        WHERE r.revision_id=NEW.revision_id AND r.basis='visual' AND m.view_id=NEW.view_id
          AND m.match_revision=NEW.match_revision AND m.capture_id=NEW.capture_id
    );
END;

-- Measurements, transformations and findings preserve structured inputs and
-- original calculations. No computation or automated classification occurs here.
CREATE TABLE obs_results (
    event_id TEXT NOT NULL, revision_id INTEGER PRIMARY KEY,
    scope TEXT NOT NULL, payload TEXT NOT NULL,
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id)
);
CREATE TABLE obs_dependencies (
    event_id TEXT NOT NULL, revision_id INTEGER NOT NULL, input_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('review','attribution','support','challenge','reference')),
    position INTEGER NOT NULL CHECK(position>=0),
    PRIMARY KEY(revision_id,input_id),
    UNIQUE(revision_id,role,position),
    CHECK(input_id < revision_id),
    FOREIGN KEY(event_id,revision_id) REFERENCES obs_revisions(event_id,revision_id),
    FOREIGN KEY(event_id,input_id) REFERENCES obs_revisions(event_id,revision_id)
);
CREATE INDEX obs_reverse_dependencies ON obs_dependencies(input_id,revision_id);

-- The API inserts members and dependencies before the immutable record that
-- closes each set. A late insertion would silently change a historical result.
CREATE TRIGGER obs_closed_participants BEFORE INSERT ON obs_participants
WHEN EXISTS (SELECT 1 FROM obs_relationships
             WHERE event_id=NEW.event_id AND relationship_id=NEW.relationship_id)
BEGIN SELECT RAISE(ABORT,'Participant set is complete'); END;
CREATE TRIGGER obs_closed_inputs BEFORE INSERT ON obs_dependencies
WHEN EXISTS (SELECT 1 FROM obs_readings WHERE revision_id=NEW.revision_id)
  OR EXISTS (SELECT 1 FROM obs_claims WHERE revision_id=NEW.revision_id)
  OR EXISTS (SELECT 1 FROM obs_results WHERE revision_id=NEW.revision_id)
BEGIN SELECT RAISE(ABORT,'Input set is complete'); END;

-- Compute invalidation from immutable tokens. Reaffirming a match or a rule
-- cannot revive an earlier reading. Never silently fall back to an old answer.
CREATE VIEW obs_invalid AS
WITH RECURSIVE invalid(revision_id, cause_id, cause) AS (
    SELECT previous, previous, 'superseded' FROM obs_revisions WHERE previous IS NOT NULL
    UNION
    SELECT r.revision_id, r.revision_id, 'rule' FROM obs_readings r
      JOIN obs_rules n ON n.previous=r.rule_revision
    UNION
    SELECT e.revision_id, e.revision_id, 'match' FROM obs_evidence e
      JOIN obs_readings r ON r.revision_id=e.revision_id
      WHERE NOT EXISTS (
          SELECT 1 FROM evidence_current_matches m
          WHERE m.event_id=e.event_id AND m.view_id=e.view_id AND m.appearance_id=r.appearance_id
            AND m.match_revision=e.match_revision AND m.capture_id=e.capture_id
      )
    UNION
    SELECT d.revision_id, i.cause_id, i.cause FROM invalid i
      JOIN obs_dependencies d ON d.input_id=i.revision_id
)
SELECT * FROM invalid;

CREATE VIEW obs_heads AS
SELECT h.*, NOT EXISTS(SELECT 1 FROM obs_invalid i WHERE i.revision_id=h.revision_id) AS valid
FROM obs_revisions h WHERE NOT EXISTS (SELECT 1 FROM obs_revisions n WHERE n.previous=h.revision_id);
CREATE VIEW obs_current AS
SELECT * FROM obs_heads WHERE valid=1;
CREATE VIEW obs_current_readings AS
SELECT h.*, r.appearance_id,r.entity_id,r.feature_id,r.rule_revision,r.region,r.side,r.state_id,r.family_id,
       r.qualifier,r.basis,r.stage,r.unproposed,r.status,r.value,r.alternatives,r.missing,r.uncertainty,
       r.negative_coverage
FROM obs_current h JOIN obs_readings r USING(event_id,revision_id);

-- All structural anchors, links, inputs and revisions are append-only.
CREATE TRIGGER obs_entities_no_update BEFORE UPDATE ON obs_entities
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_entities_no_delete BEFORE DELETE ON obs_entities
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_relationships_no_update BEFORE UPDATE ON obs_relationships
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_relationships_no_delete BEFORE DELETE ON obs_relationships
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_participants_no_update BEFORE UPDATE ON obs_participants
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_participants_no_delete BEFORE DELETE ON obs_participants
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_families_no_update BEFORE UPDATE ON obs_families
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_families_no_delete BEFORE DELETE ON obs_families
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_rules_no_update BEFORE UPDATE ON obs_rules
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_rules_no_delete BEFORE DELETE ON obs_rules
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_revisions_no_update BEFORE UPDATE ON obs_revisions
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_revisions_no_delete BEFORE DELETE ON obs_revisions
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_readings_no_update BEFORE UPDATE ON obs_readings
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_readings_no_delete BEFORE DELETE ON obs_readings
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_claims_no_update BEFORE UPDATE ON obs_claims
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_claims_no_delete BEFORE DELETE ON obs_claims
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_blind_views_no_update BEFORE UPDATE ON obs_blind_views
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_blind_views_no_delete BEFORE DELETE ON obs_blind_views
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_evidence_no_update BEFORE UPDATE ON obs_evidence
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_evidence_no_delete BEFORE DELETE ON obs_evidence
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_results_no_update BEFORE UPDATE ON obs_results
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_results_no_delete BEFORE DELETE ON obs_results
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_dependencies_no_update BEFORE UPDATE ON obs_dependencies
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;
CREATE TRIGGER obs_dependencies_no_delete BEFORE DELETE ON obs_dependencies
BEGIN SELECT RAISE(ABORT,'Immutable observation record'); END;

-- SQLite's REPLACE may implicitly delete a conflicting row without running
-- DELETE triggers. Reject collisions on immutable identities before insertion.
CREATE TRIGGER obs_rules_no_replace BEFORE INSERT ON obs_rules
WHEN EXISTS (SELECT 1 FROM obs_rules WHERE rule_revision=NEW.rule_revision
    OR previous=NEW.previous OR (NEW.previous IS NULL AND previous IS NULL AND feature_id=NEW.feature_id))
BEGIN SELECT RAISE(ABORT,'Existing rule revision'); END;
CREATE TRIGGER obs_revisions_no_replace BEFORE INSERT ON obs_revisions
WHEN EXISTS (SELECT 1 FROM obs_revisions WHERE revision_id=NEW.revision_id OR previous=NEW.previous
    OR (NEW.previous IS NULL AND previous IS NULL AND event_id=NEW.event_id
        AND kind=NEW.kind AND stream=NEW.stream))
BEGIN SELECT RAISE(ABORT,'Existing research revision'); END;
CREATE TRIGGER obs_entities_no_replace BEFORE INSERT ON obs_entities
WHEN EXISTS (SELECT 1 FROM obs_entities WHERE event_id=NEW.event_id AND
    (entity_id=NEW.entity_id OR (appearance_id=NEW.appearance_id AND kind=NEW.kind
                               AND kind IN ('subject','appearance'))))
BEGIN SELECT RAISE(ABORT,'Existing entity'); END;
CREATE TRIGGER obs_families_no_replace BEFORE INSERT ON obs_families
WHEN EXISTS (SELECT 1 FROM obs_families WHERE event_id=NEW.event_id AND family_id=NEW.family_id)
BEGIN SELECT RAISE(ABORT,'Existing design family'); END;
CREATE TRIGGER obs_relationships_no_replace BEFORE INSERT ON obs_relationships
WHEN EXISTS (SELECT 1 FROM obs_relationships WHERE event_id=NEW.event_id
    AND (relationship_id=NEW.relationship_id OR (predicate=NEW.predicate AND endpoints=NEW.endpoints)))
BEGIN SELECT RAISE(ABORT,'Existing relationship'); END;
CREATE TRIGGER obs_participants_no_replace BEFORE INSERT ON obs_participants
WHEN EXISTS (SELECT 1 FROM obs_participants WHERE event_id=NEW.event_id
    AND relationship_id=NEW.relationship_id AND (position=NEW.position OR entity_id=NEW.entity_id))
BEGIN SELECT RAISE(ABORT,'Existing participant'); END;
CREATE TRIGGER obs_readings_no_replace BEFORE INSERT ON obs_readings
WHEN EXISTS (SELECT 1 FROM obs_readings WHERE revision_id=NEW.revision_id)
BEGIN SELECT RAISE(ABORT,'Existing reading'); END;
CREATE TRIGGER obs_claims_no_replace BEFORE INSERT ON obs_claims
WHEN EXISTS (SELECT 1 FROM obs_claims WHERE revision_id=NEW.revision_id)
BEGIN SELECT RAISE(ABORT,'Existing claim'); END;
CREATE TRIGGER obs_results_no_replace BEFORE INSERT ON obs_results
WHEN EXISTS (SELECT 1 FROM obs_results WHERE revision_id=NEW.revision_id)
BEGIN SELECT RAISE(ABORT,'Existing result'); END;
CREATE TRIGGER obs_blind_views_no_replace BEFORE INSERT ON obs_blind_views
WHEN EXISTS (SELECT 1 FROM obs_blind_views WHERE token=NEW.token OR
    (event_id=NEW.event_id AND appearance_id=NEW.appearance_id AND reviewer=NEW.reviewer
     AND view_id=NEW.view_id AND match_revision=NEW.match_revision))
BEGIN SELECT RAISE(ABORT,'Existing review token'); END;
CREATE TRIGGER obs_dependencies_no_replace BEFORE INSERT ON obs_dependencies
WHEN EXISTS (SELECT 1 FROM obs_dependencies WHERE revision_id=NEW.revision_id
    AND (input_id=NEW.input_id OR (role=NEW.role AND position=NEW.position)))
BEGIN SELECT RAISE(ABORT,'Existing input'); END;
CREATE TRIGGER obs_evidence_no_replace BEFORE INSERT ON obs_evidence
WHEN EXISTS (SELECT 1 FROM obs_evidence WHERE revision_id=NEW.revision_id
    AND view_id=NEW.view_id AND side=NEW.side AND clue=NEW.clue)
BEGIN SELECT RAISE(ABORT,'Existing evidence link'); END;
