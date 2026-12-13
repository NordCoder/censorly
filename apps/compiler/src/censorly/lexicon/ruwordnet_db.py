"""Import the documented python-ruwordnet 2021 SQLite conversion.

The optional upstream wrapper supplies table names/column metadata only.
No upstream code participates in matching. The input database is read-only.
"""

from contextlib import closing
from pathlib import Path
import sqlite3

from .adapters import Parsed, Relation, Sense, Synset, pos
from .sources import SOURCES, Source
from .store import connect, digest, write

# Table object, relationship kind, edge endpoints. These are the directions
# used in upstream conversion.py; non-matching relations remain typed.
_TABLES = (
    ("hypernymy_table", "hypernym", "hyponym_id", "hypernym_id"),
    ("instances_table", "instance hypernym", "instance_id", "class_id"),
    ("domains_table", "domain", "domain_item_id", "domain_id"),
    ("meronymy_table", "part holonym", "meronym_id", "holonym_id"),
    ("pos_synonymy_table", "POS-synonymy", "left_id", "right_id"),
    ("antonymy_table", "antonym", "left_id", "right_id"),
    ("entailment_table", "entailment", "premise_id", "conclusion_id"),
    ("cause_table", "cause", "cause_id", "effect_id"),
    ("related_table", "related", "left_id", "right_id"),
    ("composition_table", "composed_of", "word_id", "phrase_id"),
    ("derivation_table", "derived_from", "source_id", "derivative_id"),
)


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def read_rows(db, table, columns):
    if any(column not in table.c for column in columns):
        raise ValueError(f"unexpected RuWordNet metadata: {table.name}")
    return db.execute(
        "SELECT " + ",".join(quote(c) for c in columns) + " FROM " + quote(table.name)
    )


def russian_pos(ident, part):
    # The upstream IDs end in -N/-V/-A. Validate both representations and
    # recover an absent/unknown POS field only from the documented suffix.
    suffix = pos(ident.rsplit("-",1)[-1])
    declared = pos(part) if isinstance(part,str) else "X"
    if declared != "X" and suffix != "X" and declared != suffix:
        raise ValueError(f"inconsistent RuWordNet POS: {ident}: {part}")
    result = declared if declared != "X" else suffix
    if result not in {"NOUN","VERB","ADJ"}:
        raise ValueError(f"unknown RuWordNet POS: {ident}: {part}")
    return result


def parse_database(path: Path, models=None) -> Parsed:
    if models is None:
        from ruwordnet import models
    result = Parsed([], [], [])
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        for ident, part, title, definition in read_rows(
            db, models.Synset.__table__, ("id", "part_of_speech", "title", "definition")
        ):
            result.synsets.append(Synset(ident, russian_pos(ident, part), title or "", definition or ""))
        parts = {s.id: s.pos for s in result.synsets}
        for ident, synset, lemma in read_rows(
            db, models.Sense.__table__, ("id", "synset_id", "lemma")
        ):
            if synset not in parts:
                raise ValueError(f"missing RuWordNet synset: {synset}")
            result.senses.append(Sense(ident, synset, lemma, parts[synset]))
        for attribute, kind, a, b in _TABLES:
            level = "sense" if attribute in {"composition_table", "derivation_table"} else "synset"
            for origin, target in read_rows(db, getattr(models, attribute), (a,b)):
                result.relations.append(Relation(level, origin, target, kind))
    return result


def import_database(destination: Path, path: Path, *, expected_sha256=None,
                    allow_dangling=False) -> dict:
    if destination.resolve() == path.resolve():
        raise ValueError("source and destination databases must differ")
    sha = digest([path])
    if expected_sha256 and sha != expected_sha256.lower():
        raise ValueError("source SHA-256 mismatch")
    parsed = parse_database(path)
    if digest([path]) != sha:
        raise ValueError("source changed during import")
    original = SOURCES["ruwordnet-2.0"]
    source = Source(original.id, original.language, original.version, original.license,
                    "https://github.com/avidale/python-ruwordnet", "sqlite")
    with closing(connect(destination, create=True)) as db, db:
        return write(db, source, parsed, sha, allow_dangling=allow_dangling)
