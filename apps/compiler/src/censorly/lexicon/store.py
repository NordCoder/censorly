"""SQLite lexical graph: transactional imports, provenance and direct queries."""

from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3

from ..normalization import normalize
from .adapters import Parsed, parse_english, parse_russian, relation_kind, russian_paths
from .schema import SCHEMA, SCHEMA_VERSION
from .sources import SOURCES, Source


def connect(path: Path, *, create: bool = False) -> sqlite3.Connection:
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path)
    else:
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    try:
        if create and version == 0:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
                raise ValueError("refusing to initialize an unrelated SQLite database")
            db.executescript("BEGIN;\n" + SCHEMA + "\nCOMMIT;")
        elif version != SCHEMA_VERSION:
            raise ValueError(f"unsupported lexical schema version: {version}")
    except BaseException:
        db.close()
        raise
    return db


def digest(paths: list[Path]) -> str:
    # For single files, standard SHA-256. For multiple files, hash sorted
    # filename/digest pairs to make the bundle fingerprint location-independent.
    hashes = []
    for path in sorted(paths, key=lambda p: p.name):
        with path.open("rb") as stream:
            hashes.append((path.name, hashlib.file_digest(stream, "sha256").hexdigest()))
    if len(hashes) == 1:
        return hashes[0][1]
    return hashlib.sha256(json.dumps(hashes, separators=(",", ":")).encode()).hexdigest()


def key(source: Source, external_id: str) -> str:
    if not external_id:
        raise ValueError("empty upstream identifier")
    return f"{source.id}:{external_id}"


def write(db: sqlite3.Connection, source: Source, parsed: Parsed, sha: str,
          *, allow_dangling: bool) -> dict:
    if not parsed.synsets or not parsed.senses:
        raise ValueError("source has no synsets or senses")
    db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)", (
        source.id, source.language, source.version, source.license, source.url, sha, "{}",
    ))
    synsets = {item.id for item in parsed.synsets}
    senses = {item.id for item in parsed.senses}
    if len(synsets) != len(parsed.synsets) or len(senses) != len(parsed.senses):
        raise ValueError("duplicate upstream identifiers")
    db.executemany("INSERT INTO synsets VALUES (?,?,?,?,?,?)", (
        (key(source, item.id), source.id, item.id, item.pos, item.label, item.definition)
        for item in parsed.synsets
    ))
    lexemes: dict[tuple[str, str], int] = {}
    forms = 0
    for item in parsed.senses:
        lemma = item.lemma.strip()
        normalized = normalize(lemma)
        if not normalized:
            raise ValueError(f"empty lemma: {item.id}")
        pair = (lemma, item.pos)
        if pair not in lexemes:
            db.execute(
                "INSERT INTO lexemes(language,lemma,normalized,pos) VALUES (?,?,?,?) "
                "ON CONFLICT(language,lemma,pos) DO NOTHING",
                (source.language, lemma, normalized, item.pos),
            )
            lexemes[pair] = db.execute(
                "SELECT id FROM lexemes WHERE language=? AND lemma=? AND pos=?",
                (source.language, lemma, item.pos),
            ).fetchone()[0]
        ident = lexemes[pair]
        db.execute("INSERT INTO senses VALUES (?,?,?,?,?)", (
            key(source, item.id), source.id, item.id, ident, key(source, item.synset),
        ))
        for form in item.forms:
            if normalize(form):
                cursor = db.execute(
                    "INSERT INTO word_forms VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                    (ident, source.id, form, normalize(form)),
                )
                forms += cursor.rowcount
    counts: Counter = Counter()
    dangling: Counter = Counter()
    for edge in parsed.relations:
        valid, table = (senses, "sense_relations") if edge.level == "sense" else (
            synsets, "synset_relations")
        if edge.origin not in valid or edge.target not in valid:
            dangling[edge.raw_kind] += 1
            if not allow_dangling:
                raise ValueError(f"unresolved {edge.level} relation: {edge.origin} -> {edge.target}")
            continue
        kind = relation_kind(edge.raw_kind)
        cursor = db.execute(
            f"INSERT INTO {table} VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
            (source.id, key(source, edge.origin), key(source, edge.target), kind, edge.raw_kind),
        )
        counts[f"{edge.level}:{kind}"] += cursor.rowcount
    report = {
        "source": source.id, "sha256": sha, "synsets": len(synsets),
        "senses": len(senses), "lexemes": len(lexemes), "forms": forms,
        "relations": dict(sorted(counts.items())),
        "unresolved": dict(sorted(dangling.items())),
    }
    db.execute("UPDATE sources SET report=? WHERE id=?", (json.dumps(report), source.id))
    return report


def import_source(db_path: Path, source_id: str, input_path: Path,
                  *, expected_sha256: str | None = None,
                  allow_dangling: bool = False) -> dict:
    if source_id not in SOURCES:
        raise ValueError(f"unknown source: {source_id}")
    source = SOURCES[source_id]
    paths = [input_path] if source.format == "wn-lmf" else russian_paths(input_path)
    sha = digest(paths)
    if expected_sha256 is not None and sha != expected_sha256.lower():
        raise ValueError("source SHA-256 mismatch")
    parsed = parse_english(input_path) if source.format == "wn-lmf" else parse_russian(input_path)
    if digest(paths) != sha:
        raise ValueError("source files changed during import")
    with closing(connect(db_path, create=True)) as db, db:
        return write(db, source, parsed, sha, allow_dangling=allow_dangling)


class Lexicon:
    """Read-only repository. Returns candidates, never decides matches."""

    def __init__(self, path: Path):
        self.db = connect(path)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def lookup(self, language: str, word: str, pos: str | None = None) -> list[dict]:
        rows = self.db.execute("""
            SELECT s.id AS sense_id, y.id AS synset_id, l.id AS lexeme_id,
                   l.lemma, l.pos, y.label, y.definition, s.source_id
            FROM senses s JOIN lexemes l ON l.id=s.lexeme_id
            JOIN synsets y ON y.id=s.synset_id
            WHERE l.language=? AND l.normalized=? AND (? IS NULL OR l.pos=?)
            ORDER BY s.id
        """, (language, normalize(word), pos, pos))
        return [dict(row) for row in rows]

    def members(self, synset_id: str) -> list[dict]:
        rows = self.db.execute("""
            SELECT s.id AS sense_id, l.lemma, l.pos
            FROM senses s JOIN lexemes l ON l.id=s.lexeme_id
            WHERE s.synset_id=? ORDER BY l.lemma,s.id
        """, (synset_id,))
        return [dict(row) for row in rows]

    def relations(self, level: str, identifier: str) -> list[dict]:
        tables = {"synset": "synset_relations", "sense": "sense_relations",
                  "lexeme": "lexeme_relations"}
        if level not in tables:
            raise ValueError("invalid graph level")
        rows = self.db.execute(
            f"SELECT * FROM {tables[level]} WHERE origin_id=? OR target_id=? "
            "ORDER BY origin_id,target_id,raw_kind", (identifier, identifier),
        )
        return [dict(row) for row in rows]

    def stats(self) -> dict:
        tables = ("sources", "lexemes", "synsets", "senses", "word_forms",
                  "synset_relations", "sense_relations", "lexeme_relations",
                  "entities", "entity_aliases", "matching_overrides")
        return {
            "counts": {table: self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                       for table in tables},
            "sources": [dict(row) | {"report": json.loads(row["report"])}
                        for row in self.db.execute("SELECT * FROM sources ORDER BY id")],
        }
