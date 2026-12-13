"""Import direct UDer 1.1 DerivBase.Ru edges as experimental lexical evidence.

No new semantic senses, family closure or guesses inferred from spelling.
"""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
import gzip
import json
from pathlib import Path

from ..normalization import normalize
from .store import connect, digest

SOURCE = "uder-derivbaseru-1.1"
CHECKSUM = "960c5f5ca0af8410223722ec9a34007d59c7ab3caf34c2cfbdbc3efadbbb7bed"
URL = ("https://huggingface.co/datasets/FrancophonIA/UDer-1.1/resolve/"
       "0101b3f23108a28cab9986eb3d1006628b604530/ru-DerivBaseRU/"
       "UDer-1.1-ru-DerivBaseRU.tsv.gz")
POS = frozenset({"NOUN","VERB","ADJ","ADV","NUM"})


@dataclass(frozen=True)
class Node:
    id: str
    lemma: str
    pos: str
    parent: str
    relation: str
    original_lemma: str = ""


def parse(path: Path):
    opener = gzip.open if path.suffix == ".gz" else open
    nodes = {}
    counts = Counter()
    with opener(path, "rt", encoding="utf-8-sig") as stream:
        for i, line in enumerate(stream,1):
            if not line.strip() or line.startswith("#"):
                continue
            fields = line.rstrip("\r\n").split("\t")
            if len(fields) != 10:
                raise ValueError(f"expected 10 UDer columns at line {i}")
            ident, _, lemma, pos, _, _, parent, rel, _, _ = fields
            if not ident or ident in nodes:
                raise ValueError(f"empty or duplicate UDer ID at line {i}")
            if not lemma or not normalize(lemma):
                raise ValueError(f"empty UDer lemma at line {i}")
            nodes[ident] = Node(ident,normalize(lemma),pos,parent,rel,lemma)
            counts["nodes"] += 1
            if parent not in {"","_"}:
                counts["parent_edges"] += 1
    if not nodes:
        raise ValueError("empty UDer source")
    return nodes, counts


def import_derivbase(db_path: Path, path: Path, *, expected_sha256=CHECKSUM):
    if not db_path.is_file() or db_path.resolve() == path.resolve():
        raise ValueError("existing lexical DB and separate UDer input required")
    sha = digest([path])
    if expected_sha256 and sha != expected_sha256.lower():
        raise ValueError("DerivBase SHA-256 mismatch")
    nodes,counts = parse(path)
    if digest([path]) != sha:
        raise ValueError("DerivBase input changed during import")
    # Distinct homonyms in UDer cannot be collapsed into a single graph node.
    multiplicity = Counter((n.lemma,n.pos) for n in nodes.values())
    with closing(connect(db_path,create=True)) as db, db:
        if not db.execute("SELECT 1 FROM sources WHERE language='ru' AND id != ?",(SOURCE,)).fetchone():
            raise ValueError("import the Russian semantic dictionary first")
        candidates = defaultdict(list)
        for row in db.execute("""
            SELECT l.id,l.normalized,l.pos,count(s.id) AS sense_count
            FROM lexemes l LEFT JOIN senses s ON s.lexeme_id=l.id
            WHERE l.language='ru' GROUP BY l.id
        """):
            candidates[(row["normalized"],row["pos"])].append((row["id"],row["sense_count"]))

        def link(node):
            key = (node.lemma,node.pos)
            if node.pos not in POS or multiplicity[key] != 1:
                return None
            values = candidates.get(key,[])
            # Require one lexical row and one known semantic sense.
            if len(values) != 1 or values[0][1] != 1:
                return None
            return values[0][0]

        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",(
            SOURCE,"ru","UDer 1.1","Apache-2.0",URL,sha,"{}"))
        for node in nodes.values():
            if node.parent in {"","_"}:
                continue
            parent = nodes.get(node.parent)
            if parent is None:
                raise ValueError(f"unresolved UDer parent: {node.parent}")
            # Accept primary derivation edges only. Secondary/JSON relations
            # and family membership are not treated as semantic evidence.
            if "Type=Derivation" not in node.relation.split("&") and "Type=Deriv" not in node.relation.split("&"):
                counts["skipped_non_derivation"] += 1
                continue
            a,b = link(parent),link(node)
            if a is None or b is None or a==b:
                counts["skipped_unlinked_or_ambiguous"] += 1
                continue
            cursor = db.execute("INSERT INTO lexeme_relations VALUES (?,?,?,?,?) ON CONFLICT DO NOTHING",
                                (SOURCE,a,b,"derivation_candidate",node.relation))
            counts["imported_edges"] += cursor.rowcount
            counts["duplicate_edges"] += 1-cursor.rowcount
        report = {"source":SOURCE,"sha256":sha,**dict(counts)}
        db.execute("UPDATE sources SET report=? WHERE id=?",(json.dumps(report),SOURCE))
    return report
