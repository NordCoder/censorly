"""Research-only RC4 materialized relation, isolated from the RC3 reader.

The baseline membership index stays factored. Extra endpoint pairs and
per-family vetoes are explicit, with exact witnesses. Query expansion is
one SQL relation, never graph traversal or feedback through a surface.
"""
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations, groupby, product
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from ..normalization import normalize
from .family_builder import FamilyLexicon
from .family_paths import TypedPathIndex, aspect_pairs
from .family_branches import BranchAudit, BranchEvidence, POS_MAP, spelling
from .wiktionary_evidence import EvidenceStore, canonical

APPLICATION_ID=0x43524334
VERSION=1
POLICY="family-evidence-v4.0-rc4-research1"
SELECTED_TYPED=frozenset({"prefix_chain","prefix_fork","verb_bridge","aspect_derivatives"})
SCHEMA="""
CREATE TABLE rc4_added(
    a INTEGER NOT NULL REFERENCES nodes(id),
    b INTEGER NOT NULL REFERENCES nodes(id),
    rule TEXT NOT NULL, proof TEXT NOT NULL, CHECK(a<b),
    PRIMARY KEY(a,b,rule)
) WITHOUT ROWID;
CREATE INDEX rc4_added_reverse ON rc4_added(b,a);
CREATE TABLE rc4_veto(
    family_id INTEGER NOT NULL,
    a INTEGER NOT NULL, b INTEGER NOT NULL,
    proof TEXT NOT NULL, CHECK(a<b),
    PRIMARY KEY(family_id,a,b),
    FOREIGN KEY(family_id,a) REFERENCES family_members(family_id,node_id),
    FOREIGN KEY(family_id,b) REFERENCES family_members(family_id,node_id)
) WITHOUT ROWID;
"""

LOOKUP="""
WITH starts AS (
    SELECT n.id FROM surface_forms s JOIN nodes n ON n.lexeme_id=s.lexeme_id
    WHERE s.surface=?
), accepted_nodes AS (
    SELECT r.node_id FROM starts s
    JOIN family_members l ON l.node_id=s.id
    JOIN family_members r ON r.family_id=l.family_id
    WHERE NOT EXISTS (
        SELECT 1 FROM rc4_veto v WHERE v.family_id=l.family_id
            AND v.a=min(s.id,r.node_id) AND v.b=max(s.id,r.node_id)
    )
    UNION
    SELECT p.b FROM starts s JOIN rc4_added p ON p.a=s.id
    UNION
    SELECT p.a FROM starts s JOIN rc4_added p ON p.b=s.id
), lexical AS (
    SELECT DISTINCT n.lexeme_id FROM accepted_nodes a JOIN nodes n ON n.id=a.node_id
)
SELECT DISTINCT s.surface FROM lexical
JOIN surface_forms s ON s.lexeme_id=lexical.lexeme_id ORDER BY s.surface
"""


class MaterializedRC4:
    def __init__(self,path):
        self.db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
        try:
            self.db.row_factory=sqlite3.Row
            if (self.db.execute("PRAGMA application_id").fetchone()[0]!=APPLICATION_ID
                    or self.db.execute("PRAGMA user_version").fetchone()[0]!=VERSION):
                raise ValueError("not a supported research RC4 database")
            self.metadata={r["key"]:json.loads(r["value"])
                           for r in self.db.execute("SELECT key,value FROM metadata")}
            if (self.metadata.get("policy")!=POLICY or
                    self.metadata.get("research_only") is not True or
                    not self.metadata.get("fingerprint")):
                raise ValueError("invalid research RC4 metadata")
        except BaseException:
            self.db.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self,*_):
        self.db.close()

    def family_surfaces(self,surface):
        return tuple(r[0] for r in self.db.execute(LOOKUP,(normalize(surface),)))

    def lexical_sources(self):
        return self.metadata["sources"]


class ResearchBuilder:
    def __init__(self,lexicon,store,pairs,aspect_source):
        self.lexicon=lexicon
        self.evidence=BranchEvidence(store)
        self.index=TypedPathIndex(lexicon.db,pairs,aspect_source)
        self.branch=BranchAudit(lexicon,self.evidence)
        # SQL prefilter avoids parsing every entry for a potential homonym.
        # It is a superset: exact spelling/POS and form-only filtering still
        # happen in BranchEvidence, so no additional evidence is inferred.
        self.possible_pivots={(r["lookup"],r["pos"]) for r in store.db.execute("""
            SELECT lookup,pos FROM entries GROUP BY lookup,pos HAVING count(*)>1
        """)}
        self.membership=defaultdict(set)
        for family,node in lexicon.db.execute("SELECT family_id,node_id FROM family_members ORDER BY family_id,node_id"):
            self.membership[node].add(family)
        self.counts=Counter()

    def ambiguous(self,node):
        n=self.index.nodes[node]
        return (n.normalized,POS_MAP.get(n.pos)) in self.possible_pivots

    def partition(self,pivot,a,b):
        if not self.ambiguous(pivot):
            return None
        nodes=self.branch.native.nodes
        return self.evidence.partition(nodes[pivot],nodes[a],nodes[b])

    def safe_path(self,path):
        a,b=path[0],path[-1]
        conflicts=[self.partition(p,a,b) for p in path[1:-1]]
        if not any(conflicts):
            return True
        nodes=self.branch.native.nodes
        return bool(self.evidence.direct_support(nodes[a],nodes[b]))

    def split_at(self,pivot,members):
        """Components incident to pivot after removal, within this family.

        Unrelated pre-existing disconnected components are not included.
        A pivot with fewer than two surviving components cannot cut any
        previously connected endpoint pair.
        """
        adj=self.branch.native.adj
        remaining=set(members)-{pivot}
        roots=sorted({n for n,_,_ in adj.get(pivot,()) if n in remaining})
        if len(roots)<2:
            return []
        components=[]
        for root in roots:
            if root not in remaining:
                continue
            remaining.remove(root)
            stack=[root]
            component={root}
            while stack:
                node=stack.pop()
                for neighbor,_,_ in adj.get(node,()):
                    if neighbor in remaining:
                        remaining.remove(neighbor)
                        component.add(neighbor)
                        stack.append(neighbor)
            components.append(component)
        return components if len(components)>1 else []

    def cut_candidates(self,members):
        """Join only disjoint branch signatures in distinct components.

        Avoid the former quadratic cross-product of all related words
        of every ambiguous member. This is a necessary cut condition,
        not an automatic veto. Group signatures before expanding pairs.
        """
        possible=set()
        for pivot in sorted(members):
            if not self.ambiguous(pivot):
                continue
            components=self.split_at(pivot,members)
            if not components:
                continue
            n=self.index.nodes[pivot]
            records=self.evidence.records(n.lemma,n.pos)
            if len(records)<2:
                continue
            by_word=defaultdict(set)
            member_words={spelling(self.index.nodes[i].lemma)
                          for component in components for i in component}
            for record,links in records:
                for word in member_words.intersection(links):
                    by_word[word].add(record)
            assigned=[]
            for component in components:
                groups=defaultdict(list)
                for ident in sorted(component):
                    word=spelling(self.index.nodes[ident].lemma)
                    if word!=spelling(n.lemma) and by_word.get(word):
                        groups[frozenset(by_word[word])].append(ident)
                if groups:
                    assigned.append(groups)
            for left,right in combinations(assigned,2):
                for l,a_nodes in left.items():
                    for r,b_nodes in right.items():
                        if l&r:
                            continue
                        for a,b in product(a_nodes,b_nodes):
                            # Identical spellings necessarily share a signature.
                            possible.add(tuple(sorted((a,b))))
        return possible

    def vetoes(self,*,max_candidates=5_000_000):
        """Enumerate actual topological cut candidates, not broad root lists."""
        rows=self.lexicon.db.execute("""
            SELECT m.family_id,m.node_id FROM family_members m
            JOIN families f ON f.id=m.family_id WHERE f.node_count>2
            ORDER BY m.family_id,m.node_id
        """)
        visits=0
        for family,group in groupby(rows,key=lambda r:r[0]):
            members=frozenset(row[1] for row in group)
            possible=self.cut_candidates(members)
            visits+=len(possible)
            if visits>max_candidates:
                raise ValueError(f"RC4 distinct branch candidate budget exceeded: {visits}")
            for a,b in sorted(possible):
                self.counts["veto_candidates"]+=1
                proof=self.branch.endpoint_cut(a,b,members)
                if proof["status"]=="cut" and not proof["direct_support"]:
                    self.counts["vetoes"]+=1
                    yield family,a,b,canonical(proof)
                elif proof["status"]=="cut":
                    self.counts["rescued_vetoes"]+=1

    def additions(self,*,max_witnesses=10_000_000):
        """Enumerate the complete native graph, not the evaluation corpus."""
        visits=0

        def accept(a,b,path):
            # Do not recreate any existing family relation as a new pair:
            # in particular a later addition must not defeat a base veto.
            if self.membership[a]&self.membership[b]:
                return False
            if not self.safe_path(path):
                self.counts["added_path_conflicts"]+=1
                return False
            return True

        for parent,children in sorted(self.index.children.items()):
            if self.index.collapsed(parent):
                continue
            for a,b in combinations(sorted(children),2):
                visits+=1
                if visits>max_witnesses:
                    raise ValueError("RC4 addition witness budget exceeded")
                if self.index.nodes[a].key==self.index.nodes[b].key:
                    continue
                support=self.index.corroboration(parent,a,b)
                if not support or not accept(a,b,(a,parent,b)):
                    continue
                proof={"nodes":[a,parent,b],"rules":[self.index.children[parent][a],
                       self.index.children[parent][b]],"corroborating_parents":support}
                yield a,b,"corroborated_siblings",canonical(proof)
        for a in sorted(self.index.nodes):
            paths=self.index.witnesses_from_nodes((a,))
            for b,witnesses in sorted(paths.items()):
                if a>=b:
                    continue
                for rule,path,edges in sorted(witnesses):
                    visits+=1
                    if visits>max_witnesses:
                        raise ValueError("RC4 addition witness budget exceeded")
                    if rule not in SELECTED_TYPED or not accept(a,b,path):
                        continue
                    yield a,b,rule,canonical({"nodes":path,"witness":self.index.describe((rule,path,edges))})


def materialize(baseline,evidence,native,output):
    baseline,evidence,native,output=map(Path,(baseline,evidence,native,output))
    if (len({p.resolve() for p in (baseline,evidence,native,output)})!=4
            or output.exists() or output.is_symlink()
            or any(Path(str(output)+s).exists() for s in ("-wal","-shm","-journal"))):
        raise ValueError("RC4 output must be new and independent")
    start=time.perf_counter()
    output.parent.mkdir(parents=True,exist_ok=True)
    fd,name=tempfile.mkstemp(prefix="."+output.name+".",suffix=".tmp",dir=output.parent)
    os.close(fd)
    temp=Path(name)
    try:
        with (FamilyLexicon(baseline) as lex, EvidenceStore(evidence) as store,
              closing(sqlite3.connect(native.resolve().as_uri()+"?mode=ro",uri=True)) as raw,
              closing(sqlite3.connect(temp)) as db):
            raw.row_factory=sqlite3.Row
            pairs,aspect_source=aspect_pairs(raw)
            # Verify the aspect/native source belongs to the same snapshot.
            for src in lex.metadata["sources"]:
                row=raw.execute("SELECT sha256 FROM sources WHERE id=?",(src["id"],)).fetchone()
                if row is None or row[0]!=src["sha256"]:
                    raise ValueError("native source mismatch with RC3")
            lex.db.backup(db)
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA journal_mode=DELETE")
            db.execute("PRAGMA synchronous=FULL")
            db.executescript(SCHEMA)
            db.execute("BEGIN")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute(f"PRAGMA user_version={VERSION}")
            builder=ResearchBuilder(lex,store,pairs,aspect_source)
            db.executemany("INSERT INTO rc4_veto VALUES (?,?,?,?)",builder.vetoes())
            db.executemany("INSERT OR IGNORE INTO rc4_added VALUES (?,?,?,?)",builder.additions())
            identity={"policy":POLICY,"research_only":True,"schema":VERSION,
                      "base_fingerprint":lex.metadata["fingerprint"],
                      "evidence_manifest":store.metadata["manifest"],
                      "aspect_source":aspect_source,
                      "rules":["corroborated_siblings",*sorted(SELECTED_TYPED)],
                      "veto_policy":"per_family_cut_with_direct_rescue",
                      "closure_policy":"unchanged_rc3",
                      "normalization":lex.metadata["normalization"],
                      "morphology":lex.metadata["morphology"],
                      "sources":[*lex.metadata["sources"],aspect_source]}
            digest=hashlib.sha256((canonical(identity)+"\n").encode())
            counts=dict(builder.counts)
            for table,order in (("rc4_veto","family_id,a,b"),("rc4_added","a,b,rule")):
                n=0
                for row in db.execute(f"SELECT * FROM {table} ORDER BY {order}"):
                    digest.update((canonical([table,list(row)])+"\n").encode())
                    n+=1
                counts[table]=n
            counts["distinct_added_pairs"]=db.execute(
                "SELECT count(*) FROM (SELECT DISTINCT a,b FROM rc4_added)").fetchone()[0]
            counts["added_by_rule"]={r[0]:r[1] for r in db.execute(
                "SELECT rule,count(*) FROM rc4_added GROUP BY rule ORDER BY rule")}
            meta={**identity,"fingerprint":digest.hexdigest(),"counts":counts}
            db.execute("DELETE FROM metadata")
            db.executemany("INSERT INTO metadata VALUES (?,?)",[(k,canonical(v)) for k,v in sorted(meta.items())])
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise ValueError("RC4 foreign key check failed")
            if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok":
                raise ValueError("RC4 integrity check failed")
            db.commit()
        with temp.open("rb") as stream:
            os.fsync(stream.fileno())
        os.link(temp,output)
        return {**meta,"database_bytes":output.stat().st_size,"seconds":time.perf_counter()-start}
    finally:
        temp.unlink(missing_ok=True)
