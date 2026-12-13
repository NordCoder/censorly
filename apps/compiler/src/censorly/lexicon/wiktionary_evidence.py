"""Research-only Russian Wiktionary evidence store.

One extracted record is one identity, NOT a proven word sense. Keep original
spelling, source line and hash; never merge records by spelling or POS.
No inference of family membership and no import into the runtime.
"""
from collections import Counter
from contextlib import closing
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import unicodedata

from ..normalization import normalize

APPLICATION_ID = 0x43574556
VERSION = 1
SOURCE_URL = "https://kaikki.org/ruwiktionary/raw-wiktextract-data.jsonl.gz"
PAGE_URL = "https://kaikki.org/ruwiktionary/rawdata.html"
SCHEMA = """
CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL) WITHOUT ROWID;
CREATE TABLE entries(
    id INTEGER PRIMARY KEY, line_sha256 TEXT NOT NULL,
    word TEXT NOT NULL, lookup TEXT NOT NULL, pos TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX entries_lookup ON entries(lookup,id);
CREATE TABLE forms(
    entry_id INTEGER NOT NULL REFERENCES entries(id),
    ordinal INTEGER NOT NULL, word TEXT NOT NULL, lookup TEXT NOT NULL,
    kind TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(entry_id,ordinal)
) WITHOUT ROWID;
CREATE INDEX forms_lookup ON forms(lookup,entry_id);
CREATE TABLE links(
    entry_id INTEGER NOT NULL REFERENCES entries(id),
    kind TEXT NOT NULL, ordinal INTEGER NOT NULL, word TEXT NOT NULL,
    lookup TEXT NOT NULL, sense_index INTEGER NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY(entry_id,kind,ordinal)
) WITHOUT ROWID;
CREATE INDEX links_lookup ON links(lookup,entry_id);
"""
MAX_LINE=16*1024*1024


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)


def lookup(word):
    # Accent folding is ONLY a search aid. Preserve source spelling and IDs.
    return normalize(unicodedata.normalize("NFC",word.replace("\u0301","")))


def single_word(word):
    return bool(re.fullmatch(r"[а-яё]+(?:-[а-яё]+)*",lookup(word)))


def sha256_file(path):
    digest=hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk:=stream.read(1024*1024):
            digest.update(chunk)
    return digest.hexdigest()


def validate_manifest(manifest):
    if (not isinstance(manifest,dict) or manifest.get("edition")!="ruwiktionary"
            or manifest.get("url")!=SOURCE_URL
            or manifest.get("lineage")!="ruwiktionary"
            or manifest.get("scope") not in {"sample","full"}
            or manifest.get("approval")!="research-only"
            or not re.fullmatch(r"[0-9a-f]{64}",str(manifest.get("sha256","")))
            or not isinstance(manifest.get("version"),str) or not manifest["version"]):
        raise ValueError("invalid Wiktionary snapshot manifest")
    return manifest


def _objects(record,key):
    values=record.get(key,[])
    if not isinstance(values,list) or any(not isinstance(v,dict) for v in values):
        raise ValueError("invalid Wiktextract list: "+key)
    return values


def _text(record,key):
    value=record.get(key,"")
    if not isinstance(value,str):
        raise ValueError("invalid Wiktextract text: "+key)
    return value


def _insert(db,line,record,raw,counts):
    word,pos=_text(record,"word"),_text(record,"pos")
    if not word or not lookup(word):
        raise ValueError("empty Russian entry")
    # Keep lexical fields only; examples, media, translations, external
    # quotations and other unnecessary content stay in the source snapshot.
    senses=_objects(record,"senses")
    selected={k:record[k] for k in ("tags","raw_tags","categories",
              "etymology_texts","etymology_links","pos_title") if k in record}
    selected["senses"]=[{k:s[k] for k in ("glosses","tags","raw_tags","form_of")
                          if k in s} for s in senses]
    db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?)",
               (line,hashlib.sha256(raw).hexdigest(),word,lookup(word),pos,canonical(selected)))
    counts["entries"]+=1
    counts["pos:"+pos]+=1
    for ordinal,form in enumerate(_objects(record,"forms")):
        spelling=_text(form,"form")
        if not spelling or not lookup(spelling):
            counts["empty_forms"]+=1
            continue
        db.execute("INSERT INTO forms VALUES (?,?,?,?,?,?)",
                   (line,ordinal,spelling,lookup(spelling),"form",canonical(form)))
        counts["forms"]+=1
    for kind in ("related","derived"):
        for ordinal,link in enumerate(_objects(record,kind)):
            spelling=_text(link,"word")
            sense=link.get("sense_index",0)
            if type(sense) is not int or sense<0:
                raise ValueError("invalid linkage sense index")
            if not spelling or not lookup(spelling):
                counts["empty_links"]+=1
                continue
            db.execute("INSERT INTO links VALUES (?,?,?,?,?,?,?)",
                       (line,kind,ordinal,spelling,lookup(spelling),sense,canonical(link)))
            counts[kind]+=1
            counts[kind+"_single_word"]+=int(single_word(spelling))
    ordinal=0
    for sense_index,sense in enumerate(senses,1):
        for link in _objects(sense,"form_of"):
            spelling=_text(link,"word")
            if not spelling or not lookup(spelling):
                counts["empty_form_of"]+=1
                continue
            db.execute("INSERT INTO links VALUES (?,?,?,?,?,?,?)",
                       (line,"form_of",ordinal,spelling,lookup(spelling),sense_index,canonical(link)))
            ordinal+=1
            counts["form_of"]+=1


def build_evidence(source,output,manifest):
    source,output=Path(source),Path(output)
    manifest=validate_manifest(manifest)
    if output.exists() or output.is_symlink() or source.resolve()==output.resolve():
        raise ValueError("evidence output must be new and separate")
    if any(Path(str(output)+suffix).exists() for suffix in ("-wal","-shm","-journal")):
        raise ValueError("evidence output has SQLite sidecars")
    before=sha256_file(source)
    if before!=manifest["sha256"]:
        raise ValueError("Wiktionary SHA-256 mismatch")
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix="."+output.name+".",suffix=".tmp",dir=output.parent)
    os.close(fd)
    temp=Path(name)
    counts=Counter()
    opener=gzip.open if source.suffix==".gz" else open
    try:
        with closing(sqlite3.connect(temp)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={VERSION}")
            db.executescript(SCHEMA)
            with opener(source,"rb") as stream:
                line=0
                while raw:=stream.readline(MAX_LINE+1):
                    line+=1
                    if len(raw)>MAX_LINE:
                        raise ValueError("oversized JSONL record")
                    if not raw.strip():
                        continue
                    record=json.loads(raw)
                    counts["input_records"]+=1
                    if not isinstance(record,dict):
                        raise ValueError(f"invalid Wiktextract object at line {line}")
                    # Raw Wiktextract emits non-lexical hard redirects as
                    # {title, redirect, pos:"hard-redirect"}, without language.
                    # They are not lexical records or equivalence evidence.
                    if record.get("pos")=="hard-redirect":
                        if not all(isinstance(record.get(k),str) and record[k].strip()
                                   for k in ("title","redirect")):
                            raise ValueError(f"invalid hard redirect at line {line}")
                        counts["hard_redirects"]+=1
                        continue
                    if not isinstance(record.get("lang_code"),str):
                        raise ValueError(f"unknown Wiktextract record at line {line}; keys={sorted(record)[:30]}")
                    if record["lang_code"]!="ru":
                        counts["other_language"]+=1
                        continue
                    try:
                        _insert(db,line,record,raw,counts)
                    except (ValueError,TypeError) as exc:
                        raise ValueError(f"invalid Russian entry at line {line}: {exc}") from exc
            if not counts["entries"]:
                raise ValueError("no Russian records")
            if manifest["scope"]=="full" and (counts["entries"]<100_000 or counts["related"]<1000):
                raise ValueError("full snapshot coverage unexpectedly small")
            if sha256_file(source)!=before:
                raise ValueError("source changed during import")
            stats=dict(sorted(counts.items()))
            meta={"schema":VERSION,"manifest":manifest,"counts":stats}
            db.executemany("INSERT INTO metadata VALUES (?,?)",
                           [(k,canonical(v)) for k,v in sorted(meta.items())])
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("evidence foreign key check failed")
            if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise ValueError("evidence integrity check failed")
            db.commit()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        # Exclusive publication, never overwrite a previously reviewed snapshot.
        os.link(temp,output)
        return {**meta,"database_bytes":output.stat().st_size}
    finally:
        temp.unlink(missing_ok=True)


class EvidenceStore:
    def __init__(self,path):
        self.db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
        try:
            if (self.db.execute("PRAGMA application_id").fetchone()[0]!=APPLICATION_ID
                    or self.db.execute("PRAGMA user_version").fetchone()[0]!=VERSION):
                raise ValueError("not a supported Wiktionary evidence database")
            self.db.row_factory=sqlite3.Row
            self.metadata={r["key"]:json.loads(r["value"]) for r in self.db.execute("SELECT * FROM metadata")}
            validate_manifest(self.metadata["manifest"])
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.db.close()

    def entries(self,word):
        return [dict(r) for r in self.db.execute("""
          SELECT e.id,e.word,e.lookup,e.pos,
                 CASE WHEN e.lookup=? THEN 'headword' ELSE 'listed_form' END AS match_kind
          FROM entries e WHERE e.id IN (
             SELECT id FROM entries WHERE lookup=?
             UNION SELECT entry_id FROM forms WHERE lookup=?
          ) ORDER BY e.id
        """,(lookup(word),)*3)]

    def links(self,entry_id):
        return [dict(r) for r in self.db.execute("""
          SELECT entry_id,kind,ordinal,word,lookup,sense_index,data
          FROM links WHERE entry_id=? ORDER BY kind,ordinal
        """,(entry_id,))]


def pair_evidence(store,left,right):
    a,b=store.entries(left),store.entries(right)
    def links(entries,other,word):
        keys={lookup(word)}|{r["lookup"] for r in other}
        out=[]
        for entry in entries:
            for link in store.links(entry["id"]):
                if link["lookup"] in keys and single_word(link["word"]):
                    # Keep attribution and tags, not copied definitions.
                    raw=json.loads(link.pop("data"))
                    out.append({**link,"entry_word":entry["word"],"entry_pos":entry["pos"],
                        "raw_tags":raw.get("raw_tags",[]),"tags":raw.get("tags",[])})
        return out
    forward,reverse=links(a,b,right),links(b,a,left)
    return {"left_entries":a,"right_entries":b,"forward":forward,"reverse":reverse,
            "shared_entry_ids":sorted({r["id"] for r in a}&{r["id"] for r in b})}


def branch_probe(store,bridge,left,right):
    """Report explicit outgoing assignments, never infer a veto from absence."""
    entries=store.entries(bridge)
    # Only actual headword records, not an unrelated paradigm containing it.
    entries=[r for r in entries if r["match_kind"]=="headword"]
    keys=lambda word:{lookup(word)}|{r["lookup"] for r in store.entries(word)}
    a,b=keys(left),keys(right)
    assignments=[]
    for entry in entries:
        links=[r for r in store.links(entry["id"]) if r["kind"]=="related" and single_word(r["word"])]
        l=[r["ordinal"] for r in links if r["lookup"] in a]
        r=[r["ordinal"] for r in links if r["lookup"] in b]
        assignments.append({"entry_id":entry["id"],"word":entry["word"],"pos":entry["pos"],
                            "left_link_ordinals":l,"right_link_ordinals":r})
    left_ids={r["entry_id"] for r in assignments if r["left_link_ordinals"]}
    right_ids={r["entry_id"] for r in assignments if r["right_link_ordinals"]}
    return {"bridge":bridge,"left":left,"right":right,"entries":assignments,
            "separate_record_support":bool(left_ids and right_ids and not left_ids&right_ids),
            "shared_record_support":bool(left_ids&right_ids)}
