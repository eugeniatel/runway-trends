PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS shows (
    id TEXT PRIMARY KEY, house TEXT NOT NULL, line TEXT NOT NULL, season TEXT NOT NULL,
    shown TEXT NOT NULL, expected INTEGER NOT NULL CHECK(expected>0), source TEXT NOT NULL, credit TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS looks (
    show_id TEXT NOT NULL REFERENCES shows(id), number INTEGER NOT NULL CHECK(number>0),
    url TEXT NOT NULL, image TEXT NOT NULL, PRIMARY KEY(show_id, number)
);
CREATE TABLE IF NOT EXISTS claims (
    show_id TEXT NOT NULL REFERENCES shows(id), speaker TEXT NOT NULL, scope TEXT NOT NULL,
    summary TEXT NOT NULL, url TEXT NOT NULL, PRIMARY KEY(show_id, speaker, scope, summary, url)
);
CREATE TABLE IF NOT EXISTS metadata_tags (
    show_id TEXT NOT NULL, number INTEGER NOT NULL, category TEXT NOT NULL,
    PRIMARY KEY(show_id,number,category), FOREIGN KEY(show_id,number) REFERENCES looks
);
CREATE TABLE IF NOT EXISTS inventories (
    id INTEGER PRIMARY KEY, show_id TEXT NOT NULL, number INTEGER NOT NULL,
    stage TEXT NOT NULL CHECK(stage IN ('draft','reviewed')), author TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, version INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '', FOREIGN KEY(show_id,number) REFERENCES looks
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY, inventory_id INTEGER NOT NULL REFERENCES inventories(id),
    family TEXT NOT NULL, category TEXT NOT NULL, subtype TEXT NOT NULL,
    evidence TEXT NOT NULL, attributes TEXT NOT NULL
);
CREATE VIEW IF NOT EXISTS current_inventory AS
SELECT i.* FROM inventories i JOIN (
  SELECT show_id, number, stage, MAX(id) AS id FROM inventories GROUP BY show_id, number, stage
) latest ON i.id=latest.id;
