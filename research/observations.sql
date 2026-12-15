-- Disposable D35/D38/D42/D45 experiment. No references to the inventory.
PRAGMA foreign_keys = ON;
PRAGMA temp_store = MEMORY;

-- Each view is already aligned to an appearance. Collection statements
-- remain available as context without being assigned to any one look.
CREATE TABLE source_views (
    view_id TEXT PRIMARY KEY NOT NULL,
    look_id TEXT,
    source TEXT NOT NULL,
    locator TEXT NOT NULL,
    capture TEXT NOT NULL,
    basis TEXT NOT NULL CHECK (basis IN ('visual', 'claim')),
    scope TEXT NOT NULL CHECK (scope IN ('collection', 'look', 'subject')),
    subject_id TEXT,
    CHECK ((look_id IS NULL) = (scope = 'collection')),
    CHECK ((subject_id IS NOT NULL) = (scope = 'subject')),
    CHECK (scope <> 'collection' OR basis = 'claim')
);

-- The target of a directed relationship belongs to the same appearance.
-- A visible form can have an ID even while its physical owner is unknown.
CREATE TABLE units (
    unit_id INTEGER PRIMARY KEY,
    look_id TEXT NOT NULL,
    subject_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    region TEXT NOT NULL,
    side TEXT NOT NULL,
    state TEXT NOT NULL,
    relation TEXT NOT NULL,
    target_id TEXT NOT NULL,
    CHECK ((relation = '') = (target_id = '')),
    UNIQUE (look_id, subject_id, kind, region, side, state, relation, target_id)
);

CREATE TABLE revisions (
    revision_id INTEGER PRIMARY KEY,
    unit_id INTEGER NOT NULL REFERENCES units,
    proposition TEXT NOT NULL,
    basis TEXT NOT NULL CHECK (basis IN ('visual', 'claim')),
    status TEXT NOT NULL CHECK (status IN (
        'present', 'absent', 'indeterminate', 'not_observable',
        'not_examined', 'not_applicable', 'conflicting'
    )),
    negative_supported INTEGER NOT NULL CHECK (negative_supported = (status = 'absent')),
    reason TEXT NOT NULL,
    method TEXT NOT NULL,
    author TEXT NOT NULL,
    stage TEXT NOT NULL CHECK (stage IN ('draft', 'blind', 'reviewed')),
    reviewer TEXT NOT NULL,
    previous INTEGER UNIQUE REFERENCES revisions,
    draft_revision INTEGER REFERENCES revisions,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK (reviewer = CASE WHEN stage = 'blind' THEN author ELSE '' END),
    CHECK ((stage = 'reviewed') = (draft_revision IS NOT NULL))
);

-- One initial revision per stream, at most one successor per revision.
CREATE UNIQUE INDEX initial_revision ON revisions
    (unit_id, proposition, basis, stage, reviewer) WHERE previous IS NULL;

CREATE TABLE evidence (
    revision_id INTEGER NOT NULL REFERENCES revisions,
    view_id TEXT NOT NULL REFERENCES source_views,
    clue TEXT NOT NULL,
    visibility TEXT CHECK (visibility IN (
        'clear', 'partial', 'occluded', 'out_of_frame', 'insufficient_resolution',
        'motion_obscured', 'lighting_obscured', 'conflicting'
    )),
    PRIMARY KEY (revision_id, view_id, clue)
);

-- Keep evidence out of the counting grain. A crop, a second angle or
-- another clue in one view can never multiply a result.
CREATE VIEW current_observations AS
SELECT u.*, r.revision_id, r.proposition, r.basis, r.status, r.negative_supported,
       r.reason, r.method, r.author, r.stage, r.reviewer, r.previous,
       r.draft_revision, r.created
FROM units u JOIN revisions r USING (unit_id)
WHERE NOT EXISTS (SELECT 1 FROM revisions n WHERE n.previous = r.revision_id);
