"""Native derivational graph. No synset alignment or dependency on RuWordNet.

Source-specific node identity is preserved. MorphyNet has no homonym IDs,
so its edges are deliberately limited to one hop. UDer paths use original IDs.
"""
from collections import Counter
from contextlib import closing
from pathlib import Path
import gzip
import json

from ..normalization import normalize
from .derivbase import parse, CHECKSUM, URL, POS
from .store import connect, digest

UDER = "uder-derivbaseru-1.1-native"
MORPHY_REV = "378144f64df58c78db5245af19d16a511ccecf3a"
MORPHY_POS = {"N":"NOUN","V":"VERB","J":"ADJ","R":"ADV"}
MORPHY_LANG = {"ru":"rus","en":"eng"}

DDL = (
    """CREATE TABLE IF NOT EXISTS derivation_nodes (
       source_id TEXT NOT NULL REFERENCES sources(id),
       node_id TEXT NOT NULL, lemma TEXT NOT NULL, normalized TEXT NOT NULL,
       pos TEXT NOT NULL, PRIMARY KEY(source_id,node_id)) WITHOUT ROWID""",
    """CREATE INDEX IF NOT EXISTS derivation_lookup
       ON derivation_nodes(source_id,normalized,pos)""",
    """CREATE TABLE IF NOT EXISTS derivation_edges (
       source_id TEXT NOT NULL, parent_id TEXT NOT NULL, child_id TEXT NOT NULL,
       raw_kind TEXT NOT NULL, PRIMARY KEY(source_id,parent_id,child_id,raw_kind),
       FOREIGN KEY(source_id,parent_id) REFERENCES derivation_nodes(source_id,node_id),
       FOREIGN KEY(source_id,child_id) REFERENCES derivation_nodes(source_id,node_id)
       ) WITHOUT ROWID""",
    """CREATE INDEX IF NOT EXISTS derivation_incoming
       ON derivation_edges(source_id,child_id,parent_id)""",
)

def morph_source(language):
    if language not in MORPHY_LANG:
        raise ValueError("unsupported MorphyNet language")
    return "morphynet-v1-"+language

def _morphynet(path):
    nodes, edges, counts = {}, set(), Counter()
    opener = gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8-sig") as stream:
        for i,line in enumerate(stream,1):
            if not line.strip():
                continue
            fields=line.rstrip("\r\n").split("\t")
            if len(fields)!=6:
                raise ValueError(f"expected six MorphyNet columns at line {i}")
            a,b,ap,bp,affix,kind=fields
            counts["input_rows"]+=1
            if ap not in MORPHY_POS or bp not in MORPHY_POS or kind not in {"prefix","suffix"}:
                counts["skipped_unsupported"]+=1
                continue
            if not a.strip() or not b.strip() or not affix.strip():
                raise ValueError(f"empty MorphyNet value at line {i}")
            def node(word,pos):
                # MorphyNet has no source homonym IDs. Preserve spelling
                # (including ё); normalize only for lookup, not identity.
                ident=json.dumps([word,pos],ensure_ascii=False,separators=(",",":"))
                nodes[ident]=(word,normalize(word),MORPHY_POS[pos])
                return ident
            left,right=node(a,ap),node(b,bp)
            if left!=right:
                edges.add((left,right,kind+":"+affix))
    return nodes,edges,counts

def _uder(path):
    raw,counts=parse(path)
    nodes={n.id:(n.lemma,n.lemma,n.pos) for n in raw.values()}
    edges=set()
    for n in raw.values():
        if n.parent in {"","_"}:
            continue
        if n.parent not in raw:
            raise ValueError(f"unresolved UDer parent: {n.parent}")
        if n.id==n.parent:
            raise ValueError("self derivation")
        if not ({"Type=Derivation","Type=Deriv"} & set(n.relation.split("&"))):
            counts["skipped_non_derivation"]+=1
            continue
        if n.pos not in POS or raw[n.parent].pos not in POS:
            counts["skipped_unsupported_pos"]+=1
            continue
        edges.add((n.parent,n.id,n.relation))
    return nodes,edges,counts

def import_wordformation(db_path: Path, path: Path, *, source: str, language: str,
                         expected_sha256: str):
    if db_path.resolve()==path.resolve():
        raise ValueError("separate source and database required")
    sha=digest([path])
    if not expected_sha256 or sha!=expected_sha256.lower():
        raise ValueError("wordformation SHA-256 mismatch")
    if source=="uder" and language=="ru":
        ident,version,license,url=UDER,"UDer 1.1","Apache-2.0",URL
        nodes,edges,counts=_uder(path)
    elif source=="morphynet":
        ident=morph_source(language)
        version,license=MORPHY_REV,"CC-BY-SA-3.0"
        lang=MORPHY_LANG[language]
        url=f"https://github.com/kbatsuren/MorphyNet/blob/{MORPHY_REV}/{lang}/{lang}.derivational.v1.tsv"
        nodes,edges,counts=_morphynet(path)
    else:
        raise ValueError("unsupported wordformation source/language")
    if not nodes or not edges or digest([path])!=sha:
        raise ValueError("empty or changed source")
    with closing(connect(db_path,create=True)) as db,db:
        db.execute("BEGIN")
        for stmt in DDL:
            db.execute(stmt)
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",
                   (ident,language,version,license,url,sha,"{}"))
        db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                       ((ident,node,*fields) for node,fields in sorted(nodes.items())))
        db.executemany("INSERT INTO derivation_edges VALUES (?,?,?,?)",
                       ((ident,*edge) for edge in sorted(edges)))
        report={"source":ident,"sha256":sha,**dict(counts),
                "nodes":len(nodes),"edges":len(edges),
                "unique_pairs":len({(a,b) for a,b,_ in edges})}
        db.execute("UPDATE sources SET report=? WHERE id=?",(json.dumps(report),ident))
    return report
