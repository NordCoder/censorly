"""Build the family RC into a separate immutable SQLite snapshot.

The native graph stays read-only. Source IDs remain distinct even when
lexemes share spelling, and overlapping families are never unioned.
"""
from collections import Counter
from contextlib import closing
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from ..normalization import normalize
from .store import connect
from .family_audit import FamilyAudit, UDER, MORPHY
from .family_candidates import category_neighborhoods, lexical_paradigms
from .family_schema import APPLICATION_ID, SCHEMA_VERSION, POLICY, NORMALIZATION, SCHEMA

USED_SOURCES = (UDER, MORPHY)


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":"))


def _hash(value):
    return hashlib.sha256(_json(value).encode("utf-8")).hexdigest()


def open_family_db(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)
    try:
        if (db.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID
                or db.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION):
            raise ValueError("not a supported family database")
        db.row_factory = sqlite3.Row
        return db
    except BaseException:
        db.close()
        raise


def _check_destination(native_path, output):
    if output.is_symlink() or native_path.resolve() == output.resolve():
        raise ValueError("family output must be separate from input")
    if output.exists():
        if os.path.samefile(native_path, output):
            raise ValueError("family output must not alias input")
        with closing(open_family_db(output)):
            pass
    if any(Path(str(output)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
        raise ValueError("output has SQLite sidecars; close writers first")


def _default_forms():
    import pymorphy3
    morph = pymorphy3.MorphAnalyzer()
    versions = {"pymorphy3":version("pymorphy3"),
                "pymorphy3-dicts-ru":version("pymorphy3-dicts-ru")}
    return lambda lemma,pos: lexical_paradigms(morph,lemma,pos), versions


def build_family_db(native_path, output, *, form_provider=None, morphology_versions=None):
    """Atomically publish after validation; injected provider is test-only."""
    native_path, output = Path(native_path), Path(output)
    started = time.perf_counter()
    _check_destination(native_path, output)
    if form_provider is None:
        if morphology_versions is not None:
            raise ValueError("versions are derived from installed morphology")
        form_provider, morphology_versions = _default_forms()
    elif not morphology_versions:
        raise ValueError("test form provider requires explicit version metadata")
    with closing(connect(native_path)) as source:
        source.execute("BEGIN")
        audit = FamilyAudit(source)
    sources = [r for r in audit.provenance if r["id"] in USED_SOURCES]
    if {r["id"] for r in sources} != set(USED_SOURCES) or any(
            not audit.by_source[s] or not audit.edge_counts[s] for s in USED_SOURCES):
        raise ValueError("both native Russian derivation sources are required")
    multi, families, topology = category_neighborhoods(audit, star=True, guard_homonyms=True)
    del multi
    active = sorted(i for s in USED_SOURCES for i in audit.by_source[s])
    node_ids = {i:j for j,i in enumerate(active,1)}
    lexemes = sorted({(audit.nodes[i].lemma,audit.nodes[i].pos) for i in active})
    lexeme_ids = {key:i for i,key in enumerate(lexemes,1)}
    output.parent.mkdir(parents=True,exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix="."+output.name+".",suffix=".tmp",dir=output.parent)
    os.close(fd)
    temp = Path(temp_name)
    identity = {"schema":SCHEMA_VERSION,"policy":POLICY,"normalization":NORMALIZATION,
                "morphology":morphology_versions,"sources":sources}
    fingerprint = hashlib.sha256()

    def feed(kind, row):
        fingerprint.update((_json([kind,row])+"\n").encode("utf-8"))

    def rows(kind, iterable):
        for row in iterable:
            feed(kind,row)
            yield row

    feed("identity", identity)
    counts = Counter()
    try:
        with closing(sqlite3.connect(temp)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            db.executescript(SCHEMA)
            db.execute("BEGIN")
            db.executemany("INSERT INTO sources VALUES (?,?,?,?,?)",
                           [(r["id"],r["version"],r["license"],r["url"],r["sha256"]) for r in sources])
            db.executemany("INSERT INTO lexemes VALUES (?,?,?,?)",rows("lexeme",(
                (j,lemma,normalize(lemma),pos) for j,(lemma,pos) in enumerate(lexemes,1))))
            db.executemany("INSERT INTO nodes VALUES (?,?,?,?)",rows("node",(
                (node_ids[i],audit.nodes[i].source,audit.nodes[i].id,
                 lexeme_ids[audit.nodes[i].lemma,audit.nodes[i].pos]) for i in active)))
            db.executemany("INSERT INTO native_edges VALUES (?,?,?,?)",rows("edge",(
                (s,node_ids[a],node_ids[b],kind) for s,a,b,kind in audit.edges if s in USED_SOURCES)))
            for family_id,(original,members) in enumerate(sorted(families.items()),1):
                source_id = audit.nodes[members[0]].source
                if any(audit.nodes[i].source != source_id for i in members):
                    raise ValueError("cross-source family forbidden")
                kind = "base" if original < len(audit.nodes) else "star"
                stable_key = _hash([POLICY,source_id,kind,sorted(audit.nodes[i].id for i in members)])
                family = (family_id,stable_key,source_id,kind,len(members))
                feed("family",family)
                db.execute("INSERT INTO families VALUES (?,?,?,?,?)",family)
                db.executemany("INSERT INTO family_members VALUES (?,?)",rows("member",
                               ((family_id,node_ids[i]) for i in sorted(members))))
            del families, node_ids, lexeme_ids, audit
            def form_rows():
                for j,(lemma,pos) in enumerate(lexemes,1):
                    forms, provenance = form_provider(lemma,pos)
                    if provenance not in {"known","anchored_suffix","lemma_only"}:
                        raise ValueError("unknown form provenance")
                    key = normalize(lemma)
                    if not key:
                        raise ValueError("empty lexical key")
                    values = {normalize(v) for v in forms} | {key}
                    values.discard("")
                    if provenance=="lemma_only" and values != {key}:
                        raise ValueError("unverified forms")
                    counts[provenance+"_lexemes"] += 1
                    for form in sorted(values):
                        origin = "lemma" if form==key else provenance
                        counts[origin+"_forms"] += 1
                        yield (form,j,origin)
            db.executemany("INSERT INTO surface_forms VALUES (?,?,?)",rows("form",form_rows()))
            logical_fingerprint = fingerprint.hexdigest()
            metadata = dict(identity,fingerprint=logical_fingerprint,topology=topology,
                            form_counts=dict(counts))
            db.executemany("INSERT INTO metadata VALUES (?,?)",
                           [(k,_json(v)) for k,v in sorted(metadata.items())])
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("family DB foreign key check failed")
            if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise ValueError("family DB integrity check failed")
            db.commit()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        _check_destination(native_path,output)
        os.replace(temp,output)
    finally:
        temp.unlink(missing_ok=True)
    return dict(metadata, database_bytes=output.stat().st_size,
                seconds=time.perf_counter()-started)


class FamilyLexicon:
    """Read-only materialized lookup: no NLP imports or graph traversal."""
    def __init__(self,path):
        self.db = open_family_db(path)
        try:
            self.metadata = {r["key"]:json.loads(r["value"])
                             for r in self.db.execute("SELECT key,value FROM metadata")}
            if (self.metadata.get("policy") != POLICY or
                    self.metadata.get("normalization") != NORMALIZATION or
                    not self.metadata.get("fingerprint")):
                raise ValueError("unsupported family policy or missing fingerprint")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.db.close()

    def families(self,surface):
        return tuple(r[0] for r in self.db.execute("""
            SELECT DISTINCT f.stable_key FROM surface_forms s
            JOIN nodes n ON n.lexeme_id=s.lexeme_id
            JOIN family_members m ON m.node_id=n.id
            JOIN families f ON f.id=m.family_id
            WHERE s.surface=? ORDER BY f.stable_key
        """,(normalize(surface),)))


    def family_surfaces(self, surface):
        """One reverse lookup and one membership expansion, never recursive.

        Return surfaces sharing at least one family with the original input.
        A surface that happens to belong to other families must not expand them.
        """
        return tuple(r[0] for r in self.db.execute("""
            WITH matched AS (
                SELECT DISTINCT m.family_id FROM surface_forms s
                JOIN nodes n ON n.lexeme_id=s.lexeme_id
                JOIN family_members m ON m.node_id=n.id
                WHERE s.surface=?
            ), lexical AS (
                SELECT DISTINCT n.lexeme_id FROM matched
                JOIN family_members m ON m.family_id=matched.family_id
                JOIN nodes n ON n.id=m.node_id
            )
            SELECT DISTINCT s.surface FROM lexical
            JOIN surface_forms s ON s.lexeme_id=lexical.lexeme_id
            ORDER BY s.surface
        """,(normalize(surface),)))

    def lexical_sources(self):
        return [dict(r) for r in self.db.execute(
            "SELECT id,version,license,sha256 FROM sources ORDER BY id")]
