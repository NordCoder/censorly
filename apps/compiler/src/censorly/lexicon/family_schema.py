"""Versioned, offline materialized family index (not the legacy graph DB)."""

APPLICATION_ID = 0x43464C58
SCHEMA_VERSION = 1
POLICY = "family-guarded-endpoints-v4.0-rc3"
NORMALIZATION = "normalization-v1"
SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE sources(
    id TEXT PRIMARY KEY, version TEXT NOT NULL, license TEXT NOT NULL,
    url TEXT NOT NULL, sha256 TEXT NOT NULL
) WITHOUT ROWID;
CREATE TABLE lexemes(
    id INTEGER PRIMARY KEY, lemma TEXT NOT NULL, normalized TEXT NOT NULL,
    pos TEXT NOT NULL, UNIQUE(lemma,pos)
);
CREATE TABLE nodes(
    id INTEGER PRIMARY KEY, source_id TEXT NOT NULL REFERENCES sources(id),
    external_id TEXT NOT NULL, lexeme_id INTEGER NOT NULL REFERENCES lexemes(id),
    UNIQUE(source_id,external_id)
);
CREATE INDEX nodes_by_lexeme ON nodes(lexeme_id,id);
CREATE TABLE native_edges(
    source_id TEXT NOT NULL REFERENCES sources(id),
    parent_id INTEGER NOT NULL REFERENCES nodes(id),
    child_id INTEGER NOT NULL REFERENCES nodes(id), raw_kind TEXT NOT NULL,
    PRIMARY KEY(source_id,parent_id,child_id,raw_kind)
) WITHOUT ROWID;
CREATE TABLE families(
    id INTEGER PRIMARY KEY, stable_key TEXT NOT NULL UNIQUE,
    source_id TEXT NOT NULL REFERENCES sources(id), kind TEXT NOT NULL,
    node_count INTEGER NOT NULL CHECK(node_count>0)
);
CREATE TABLE family_members(
    family_id INTEGER NOT NULL REFERENCES families(id),
    node_id INTEGER NOT NULL REFERENCES nodes(id),
    PRIMARY KEY(family_id,node_id)
) WITHOUT ROWID;
CREATE INDEX memberships_by_node ON family_members(node_id,family_id);
CREATE TABLE surface_forms(
    surface TEXT NOT NULL, lexeme_id INTEGER NOT NULL REFERENCES lexemes(id),
    provenance TEXT NOT NULL CHECK(provenance IN ('lemma','known','anchored_suffix')),
    PRIMARY KEY(surface,lexeme_id)
) WITHOUT ROWID;
CREATE INDEX forms_by_lexeme ON surface_forms(lexeme_id,surface);
"""
