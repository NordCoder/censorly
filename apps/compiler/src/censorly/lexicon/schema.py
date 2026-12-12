"""Lexicon schema v1; no dependencies beyond SQLite."""

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE sources (
    id TEXT PRIMARY KEY,
    language TEXT NOT NULL CHECK(language IN ('ru','en')),
    version TEXT NOT NULL,
    license TEXT NOT NULL,
    url TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    report TEXT NOT NULL
);
CREATE TABLE lexemes (
    id INTEGER PRIMARY KEY,
    language TEXT NOT NULL CHECK(language IN ('ru','en')),
    lemma TEXT NOT NULL,
    normalized TEXT NOT NULL,
    pos TEXT NOT NULL,
    UNIQUE(language, lemma, pos)
);
CREATE INDEX lexeme_lookup ON lexemes(language, normalized, pos);
CREATE TABLE synsets (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id),
    external_id TEXT NOT NULL,
    pos TEXT NOT NULL,
    label TEXT NOT NULL,
    definition TEXT NOT NULL,
    UNIQUE(source_id, external_id)
);
CREATE TABLE senses (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES sources(id),
    external_id TEXT NOT NULL,
    lexeme_id INTEGER NOT NULL REFERENCES lexemes(id),
    synset_id TEXT NOT NULL REFERENCES synsets(id),
    UNIQUE(source_id, external_id)
);
CREATE INDEX senses_lexeme ON senses(lexeme_id);
CREATE INDEX senses_synset ON senses(synset_id);
CREATE TABLE synset_relations (
    source_id TEXT NOT NULL REFERENCES sources(id),
    origin_id TEXT NOT NULL REFERENCES synsets(id),
    target_id TEXT NOT NULL REFERENCES synsets(id),
    kind TEXT NOT NULL,
    raw_kind TEXT NOT NULL,
    PRIMARY KEY(source_id, origin_id, target_id, raw_kind)
) WITHOUT ROWID;
CREATE INDEX synset_incoming ON synset_relations(target_id, kind);
CREATE INDEX synset_outgoing ON synset_relations(origin_id, kind);
CREATE TABLE sense_relations (
    source_id TEXT NOT NULL REFERENCES sources(id),
    origin_id TEXT NOT NULL REFERENCES senses(id),
    target_id TEXT NOT NULL REFERENCES senses(id),
    kind TEXT NOT NULL,
    raw_kind TEXT NOT NULL,
    PRIMARY KEY(source_id, origin_id, target_id, raw_kind)
) WITHOUT ROWID;
CREATE INDEX sense_incoming ON sense_relations(target_id, kind);
CREATE INDEX sense_outgoing ON sense_relations(origin_id, kind);
CREATE TABLE word_forms (
    lexeme_id INTEGER NOT NULL REFERENCES lexemes(id),
    source_id TEXT NOT NULL REFERENCES sources(id),
    form TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(lexeme_id, source_id, form)
) WITHOUT ROWID;
CREATE INDEX form_lookup ON word_forms(normalized);
CREATE TABLE lexeme_relations (
    source_id TEXT NOT NULL REFERENCES sources(id),
    origin_id INTEGER NOT NULL REFERENCES lexemes(id),
    target_id INTEGER NOT NULL REFERENCES lexemes(id),
    kind TEXT NOT NULL,
    raw_kind TEXT NOT NULL,
    PRIMARY KEY(source_id, origin_id, target_id, raw_kind)
) WITHOUT ROWID;
CREATE INDEX lexeme_incoming ON lexeme_relations(target_id, kind);
CREATE INDEX lexeme_outgoing ON lexeme_relations(origin_id, kind);
CREATE TABLE entities (
    id TEXT PRIMARY KEY
);
CREATE TABLE entity_aliases (
    entity_id TEXT NOT NULL REFERENCES entities(id),
    source_id TEXT NOT NULL REFERENCES sources(id),
    language TEXT NOT NULL CHECK(language IN ('ru','en')),
    alias TEXT NOT NULL,
    normalized TEXT NOT NULL,
    PRIMARY KEY(entity_id, source_id, language, alias)
) WITHOUT ROWID;
CREATE INDEX alias_lookup ON entity_aliases(language, normalized);
CREATE TABLE matching_overrides (
    language TEXT NOT NULL CHECK(language IN ('ru','en')),
    guess TEXT NOT NULL,
    target TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN ('allow','deny')),
    reason TEXT NOT NULL,
    PRIMARY KEY(language, guess, target)
) WITHOUT ROWID;
PRAGMA user_version=1;
"""
