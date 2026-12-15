-- D35. No dependency on legacy shows or their numbered looks.
CREATE TABLE evidence_events (
    event_id TEXT NOT NULL PRIMARY KEY CHECK(length(trim(event_id)) > 0),
    house TEXT, creative_direction TEXT, name TEXT, season TEXT, year INTEGER,
    shown TEXT, line TEXT, positioning TEXT, scope TEXT, format TEXT,
    exclusions TEXT, limitations TEXT, expected INTEGER CHECK(expected > 0),
    verified_total INTEGER CHECK(verified_total > 0), total_basis TEXT,
    sequence_gaps INTEGER CHECK(sequence_gaps >= 0), gap_basis TEXT,
    CHECK((verified_total IS NULL) = (total_basis IS NULL)),
    CHECK((sequence_gaps IS NULL) = (gap_basis IS NULL))
);

CREATE TABLE evidence_sources (
    event_id TEXT NOT NULL REFERENCES evidence_events,
    source_id TEXT NOT NULL CHECK(length(trim(source_id)) > 0),
    locator TEXT NOT NULL CHECK(length(trim(locator)) > 0),
    medium TEXT NOT NULL CHECK(medium IN ('photo','video','document')),
    category TEXT, publisher TEXT, version TEXT, published_on TEXT, recorded_on TEXT,
    credit TEXT, provenance TEXT, resolution TEXT, quality TEXT, historical_coverage TEXT,
    cost TEXT, access TEXT, limitations TEXT, scope TEXT, completeness TEXT,
    stated_count INTEGER CHECK(stated_count > 0),
    numbering TEXT NOT NULL DEFAULT 'unknown' CHECK(numbering IN ('unknown','one_based','other')),
    availability TEXT NOT NULL DEFAULT 'unknown'
        CHECK(availability IN ('unknown','unavailable','unreviewed','inadequate','available')),
    PRIMARY KEY(event_id,source_id)
);

-- Rights are explicitly reviewed separately from untrusted intake data.
CREATE TABLE evidence_permissions (
    event_id TEXT NOT NULL, source_id TEXT NOT NULL,
    action TEXT NOT NULL CHECK(action IN
        ('retrieval','storage','derivatives','automated_analysis','training','evaluation','publication')),
    revision INTEGER NOT NULL CHECK(revision > 0),
    decision TEXT NOT NULL CHECK(decision IN ('unknown','allowed','denied')),
    reviewer TEXT NOT NULL CHECK(length(trim(reviewer)) > 0),
    basis TEXT NOT NULL CHECK(length(trim(basis)) > 0),
    expires_on TEXT, recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(event_id,source_id,action,revision),
    FOREIGN KEY(event_id,source_id) REFERENCES evidence_sources
);

-- A capture groups an original, derivatives, and related frames. A documented
-- original sequence is distinct from independence from the fashion house.
CREATE TABLE evidence_captures (
    event_id TEXT NOT NULL REFERENCES evidence_events,
    capture_id TEXT NOT NULL CHECK(length(trim(capture_id)) > 0),
    photographer TEXT, agency TEXT, origin TEXT, sequence_id TEXT,
    independence_group TEXT, independence_basis TEXT,
    house_relation TEXT NOT NULL DEFAULT 'unknown'
        CHECK(house_relation IN ('unknown','supplied','independent')),
    basis TEXT,
    CHECK((independence_group IS NULL) = (independence_basis IS NULL)),
    CHECK((sequence_id IS NULL AND house_relation='unknown') OR length(trim(coalesce(basis,''))) > 0),
    PRIMARY KEY(event_id,capture_id)
);

CREATE TABLE evidence_slots (
    event_id TEXT NOT NULL, slot_id TEXT NOT NULL CHECK(length(trim(slot_id)) > 0),
    source_id TEXT NOT NULL, capture_id TEXT NOT NULL,
    locator TEXT NOT NULL CHECK(length(trim(locator)) > 0),
    position TEXT, ordinal INTEGER CHECK(ordinal > 0),
    asset_url TEXT, local_path TEXT, sha256 TEXT, credit TEXT,
    width INTEGER CHECK(width > 0), height INTEGER CHECK(height > 0),
    kind TEXT NOT NULL CHECK(kind IN ('photo','detail','frame','clip','crop','resize','syndication')),
    parent_id TEXT, start_ms INTEGER CHECK(start_ms >= 0), end_ms INTEGER,
    edit TEXT CHECK(edit IN ('unknown','continuous','cut','replay','slow_motion','edited')),
    playback REAL CHECK(playback > 0), timebase_verified INTEGER CHECK(timebase_verified IN (0,1)),
    phase TEXT, notes TEXT,
    PRIMARY KEY(event_id,slot_id),
    UNIQUE(event_id,slot_id,capture_id),
    UNIQUE(event_id,source_id,ordinal),
    FOREIGN KEY(event_id,source_id) REFERENCES evidence_sources,
    FOREIGN KEY(event_id,capture_id) REFERENCES evidence_captures,
    FOREIGN KEY(event_id,parent_id,capture_id) REFERENCES evidence_slots(event_id,slot_id,capture_id),
    CHECK((kind IN ('crop','resize','syndication')) = (parent_id IS NOT NULL)),
    CHECK(parent_id IS NULL OR parent_id <> slot_id),
    CHECK((kind IN ('frame','clip')) = (start_ms IS NOT NULL)),
    CHECK((kind = 'clip') = (end_ms IS NOT NULL)),
    CHECK(end_ms IS NULL OR end_ms > start_ms),
    CHECK(start_ms IS NOT NULL OR
          (edit IS NULL AND playback IS NULL AND timebase_verified IS NULL AND phase IS NULL))
);
CREATE UNIQUE INDEX evidence_unique_position ON evidence_slots(event_id,source_id,position)
    WHERE parent_id IS NULL;
CREATE INDEX evidence_slot_capture ON evidence_slots(event_id,capture_id);

-- Exact identifiers for assets at a particular instant or interval. One asset
-- can have several identifiers, none of which may split across capture groups.
CREATE TABLE evidence_assets (
    event_id TEXT NOT NULL, identity TEXT NOT NULL, capture_id TEXT NOT NULL,
    PRIMARY KEY(event_id,identity),
    FOREIGN KEY(event_id,capture_id) REFERENCES evidence_captures
);

CREATE TABLE evidence_subjects (
    event_id TEXT NOT NULL, capture_id TEXT NOT NULL,
    subject_id TEXT NOT NULL CHECK(length(trim(subject_id)) > 0),
    PRIMARY KEY(event_id,capture_id,subject_id),
    FOREIGN KEY(event_id,capture_id) REFERENCES evidence_captures
);

CREATE TABLE evidence_views (
    event_id TEXT NOT NULL, view_id TEXT NOT NULL CHECK(length(trim(view_id)) > 0),
    slot_id TEXT NOT NULL, capture_id TEXT NOT NULL, subject_id TEXT NOT NULL,
    angle TEXT CHECK(angle IN ('front','three_quarter','side','back','other','unknown')),
    usable INTEGER CHECK(usable IN (0,1)), limitation TEXT, anchors TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY(event_id,view_id),
    UNIQUE(event_id,slot_id,subject_id),
    FOREIGN KEY(event_id,slot_id,capture_id) REFERENCES evidence_slots(event_id,slot_id,capture_id),
    FOREIGN KEY(event_id,capture_id,subject_id) REFERENCES evidence_subjects
);
CREATE INDEX evidence_view_subject ON evidence_views(event_id,capture_id,subject_id);

CREATE TABLE evidence_appearances (
    event_id TEXT NOT NULL REFERENCES evidence_events,
    appearance_id TEXT NOT NULL CHECK(length(trim(appearance_id)) > 0),
    walk_id TEXT NOT NULL CHECK(length(trim(walk_id)) > 0),
    basis TEXT NOT NULL CHECK(length(trim(basis)) > 0), anchors TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY(event_id,appearance_id),
    UNIQUE(event_id,walk_id)
);

CREATE TABLE evidence_states (
    event_id TEXT NOT NULL, appearance_id TEXT NOT NULL,
    state_id TEXT NOT NULL CHECK(length(trim(state_id)) > 0),
    description TEXT NOT NULL, ordinal INTEGER CHECK(ordinal > 0),
    PRIMARY KEY(event_id,appearance_id,state_id),
    UNIQUE(event_id,appearance_id,ordinal),
    FOREIGN KEY(event_id,appearance_id) REFERENCES evidence_appearances
);

CREATE TABLE evidence_reviews (
    event_id TEXT NOT NULL, view_id TEXT NOT NULL, match_revision INTEGER NOT NULL CHECK(match_revision > 0),
    status TEXT NOT NULL CHECK(status IN ('candidate','matched','disputed','rejected')),
    appearance_id TEXT NOT NULL, role TEXT CHECK(role IN ('walk','finale','replay')),
    state_id TEXT, reviewer TEXT NOT NULL CHECK(length(trim(reviewer)) > 0),
    basis TEXT NOT NULL CHECK(length(trim(basis)) > 0), alternative TEXT,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(event_id,view_id,match_revision),
    FOREIGN KEY(event_id,view_id) REFERENCES evidence_views,
    FOREIGN KEY(event_id,appearance_id) REFERENCES evidence_appearances,
    FOREIGN KEY(event_id,appearance_id,state_id) REFERENCES evidence_states,
    CHECK((status='matched') = (role IS NOT NULL)),
    CHECK(state_id IS NULL OR status='matched')
);
CREATE TRIGGER evidence_revision_guard BEFORE INSERT ON evidence_reviews
WHEN NEW.match_revision <> (SELECT coalesce(max(match_revision),0)+1 FROM evidence_reviews
                            WHERE event_id=NEW.event_id AND view_id=NEW.view_id)
BEGIN SELECT RAISE(ABORT,'Stale match revision'); END;
CREATE TRIGGER evidence_reviews_immutable BEFORE UPDATE ON evidence_reviews
BEGIN SELECT RAISE(ABORT,'Immutable evidence review'); END;
CREATE TRIGGER evidence_reviews_preserve BEFORE DELETE ON evidence_reviews
BEGIN SELECT RAISE(ABORT,'Immutable evidence review'); END;
CREATE TRIGGER evidence_permissions_immutable BEFORE UPDATE ON evidence_permissions
BEGIN SELECT RAISE(ABORT,'Immutable permission decision'); END;
CREATE TRIGGER evidence_permissions_preserve BEFORE DELETE ON evidence_permissions
BEGIN SELECT RAISE(ABORT,'Immutable permission decision'); END;

-- Follow the same subject through nested derivatives, including a crop
-- of a resized frame. A derivative cannot turn a repeat into a first walk.
CREATE VIEW evidence_ancestors AS
WITH RECURSIVE chain(event_id,view_id,subject_id,parent_id) AS (
    SELECT v.event_id,v.view_id,v.subject_id,s.parent_id FROM evidence_views v
    JOIN evidence_slots s USING(event_id,slot_id) WHERE s.parent_id IS NOT NULL
    UNION ALL
    SELECT c.event_id,c.view_id,c.subject_id,s.parent_id FROM chain c
    JOIN evidence_slots s ON s.event_id=c.event_id AND s.slot_id=c.parent_id
    WHERE s.parent_id IS NOT NULL
)
SELECT c.event_id,c.view_id,v.view_id AS ancestor_id,s.edit FROM chain c
JOIN evidence_views v ON c.event_id=v.event_id AND c.parent_id=v.slot_id AND c.subject_id=v.subject_id
JOIN evidence_slots s ON v.event_id=s.event_id AND v.slot_id=s.slot_id;

-- A disputed track or conflicting current assignment withholds the entire
-- subject track. Replays require an independently supported primary walk.
CREATE VIEW evidence_dispositions AS
WITH latest AS (
    SELECT v.event_id,v.view_id,v.capture_id,v.subject_id,v.slot_id,
           r.match_revision,r.appearance_id,r.role,r.state_id,coalesce(r.status,'unmatched') AS decision
    FROM evidence_views v LEFT JOIN evidence_reviews r ON
         r.event_id=v.event_id AND r.view_id=v.view_id AND r.match_revision=(
             SELECT max(h.match_revision) FROM evidence_reviews h
             WHERE h.event_id=v.event_id AND h.view_id=v.view_id)
), conflicts AS (
    SELECT event_id,capture_id,subject_id FROM latest
    WHERE decision IN ('matched','disputed') GROUP BY event_id,capture_id,subject_id
    HAVING count(DISTINCT appearance_id)>1 OR max(decision='disputed')
    UNION
    SELECT l.event_id,l.capture_id,l.subject_id FROM latest l JOIN latest b
      ON b.event_id=l.event_id AND b.slot_id=l.slot_id AND b.subject_id<>l.subject_id
     AND b.appearance_id=l.appearance_id AND l.decision='matched' AND b.decision='matched'
), checked AS (
    SELECT l.*, CASE WHEN (c.capture_id IS NOT NULL AND l.decision='matched')
                 OR (l.role='walk' AND EXISTS (
                     SELECT 1 FROM evidence_ancestors a JOIN latest p
                     ON p.event_id=a.event_id AND p.view_id=a.ancestor_id
                     WHERE a.event_id=l.event_id AND a.view_id=l.view_id
                       AND (a.edit='replay' OR p.role IN ('finale','replay'))))
                 THEN 'disputed' ELSE l.decision END AS checked_status
    FROM latest l LEFT JOIN conflicts c USING(event_id,capture_id,subject_id)
)
SELECT a.event_id,a.view_id,a.capture_id,a.match_revision,a.appearance_id,a.role,a.state_id,
       a.decision,CASE WHEN a.checked_status='matched' AND a.role IN ('finale','replay')
         AND NOT EXISTS (SELECT 1 FROM checked p WHERE p.event_id=a.event_id
                         AND p.appearance_id=a.appearance_id AND p.role='walk'
                         AND p.checked_status='matched')
         THEN 'candidate' ELSE a.checked_status END AS status
FROM checked a;

CREATE VIEW evidence_current_matches AS
SELECT event_id,view_id,appearance_id,match_revision,capture_id
FROM evidence_dispositions WHERE status='matched';

-- A local precedence assertion is neither a full ordering nor adjacency.
CREATE TABLE evidence_orders (
    event_id TEXT NOT NULL, order_id TEXT NOT NULL CHECK(length(trim(order_id)) > 0),
    revision INTEGER NOT NULL CHECK(revision > 0),
    kind TEXT NOT NULL CHECK(kind IN ('planned','published','observed','edited','reconciled')),
    status TEXT NOT NULL CHECK(status IN ('supported','disputed','rejected')),
    source_id TEXT NOT NULL, locator TEXT NOT NULL,
    before_view TEXT NOT NULL, before_revision INTEGER NOT NULL,
    after_view TEXT NOT NULL, after_revision INTEGER NOT NULL,
    basis TEXT NOT NULL, reviewer TEXT NOT NULL, alternative TEXT,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(event_id,order_id,revision),
    FOREIGN KEY(event_id,source_id) REFERENCES evidence_sources,
    FOREIGN KEY(event_id,before_view,before_revision) REFERENCES evidence_reviews,
    FOREIGN KEY(event_id,after_view,after_revision) REFERENCES evidence_reviews,
    CHECK(before_view <> after_view)
);

-- D36-D37. Declare the opportunity independently of whether any source
-- resolves it. A target can be one appearance-region or e.g. one digit.
CREATE TABLE evidence_targets (
    event_id TEXT NOT NULL, target_id TEXT NOT NULL CHECK(length(trim(target_id)) > 0),
    appearance_id TEXT NOT NULL, region TEXT NOT NULL, side TEXT NOT NULL,
    feature TEXT, unit TEXT NOT NULL, eligibility TEXT NOT NULL
        CHECK(eligibility IN ('eligible','excluded','unknown')),
    requirement TEXT NOT NULL, basis TEXT NOT NULL,
    PRIMARY KEY(event_id,target_id),
    FOREIGN KEY(event_id,appearance_id) REFERENCES evidence_appearances
);
CREATE UNIQUE INDEX evidence_opportunity ON evidence_targets
    (event_id,appearance_id,region,side,coalesce(feature,''),unit);
CREATE UNIQUE INDEX evidence_anatomical_region ON evidence_targets
    (event_id,appearance_id,region,side) WHERE feature IS NULL;

CREATE TABLE evidence_assessments (
    event_id TEXT NOT NULL, target_id TEXT NOT NULL, view_id TEXT NOT NULL,
    match_revision INTEGER NOT NULL, revision INTEGER NOT NULL CHECK(revision > 0),
    visibility TEXT NOT NULL CHECK(visibility IN ('clear','partial','occluded','out_of_frame',
        'insufficient_resolution','motion_obscured','lighting_obscured','conflicting','unexamined')),
    adequate INTEGER CHECK(adequate IN (0,1)), measurable INTEGER CHECK(measurable IN (0,1)),
    cue TEXT NOT NULL, alternative TEXT, limitation TEXT, next_evidence TEXT, reviewer TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(event_id,target_id,view_id,revision),
    FOREIGN KEY(event_id,target_id) REFERENCES evidence_targets,
    FOREIGN KEY(event_id,view_id,match_revision) REFERENCES evidence_reviews,
    CHECK(adequate IS NOT 1 OR visibility='clear'),
    CHECK(measurable IS NOT 1 OR adequate IS 1)
);

CREATE TRIGGER evidence_orders_immutable BEFORE UPDATE ON evidence_orders
BEGIN SELECT RAISE(ABORT,'Immutable order review'); END;
CREATE TRIGGER evidence_orders_preserve BEFORE DELETE ON evidence_orders
BEGIN SELECT RAISE(ABORT,'Immutable order review'); END;
CREATE TRIGGER evidence_assessments_immutable BEFORE UPDATE ON evidence_assessments
BEGIN SELECT RAISE(ABORT,'Immutable visibility review'); END;
CREATE TRIGGER evidence_assessments_preserve BEFORE DELETE ON evidence_assessments
BEGIN SELECT RAISE(ABORT,'Immutable visibility review'); END;
