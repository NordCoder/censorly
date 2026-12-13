"""RC4.1 shadow experiment: exact siblings in source-native lexical graphs.

No corpus labels are used to construct candidates. No database or production
matcher is changed. All projections use the actual materialized surface forms.
"""
from collections import defaultdict, Counter
from dataclasses import dataclass
from functools import lru_cache
import math

from ..normalization import normalize
from ..matching import MatchTarget
from ..compilation.acceptance import metrics
from .family_audit import UDER, MORPHY
from .family_stress import homonym_triads, percentile


@dataclass(frozen=True)
class Node:
    id: int
    source: str
    external_id: str
    lexeme_id: int
    lemma: str
    normalized: str
    pos: str

    @property
    def key(self):
        # Preserve ё and source spelling in cross-source corroboration.
        return self.lemma.lower(), self.pos

    def label(self):
        return {"source":self.source,"id":self.external_id,"lemma":self.lemma,"pos":self.pos}


POLICIES = (
    "all_siblings", "verb_siblings", "uder_verb_siblings",
    "guarded_siblings", "guarded_verb_or_mixed",
    "corroborated_siblings", "guarded_hybrid",
)


class SiblingIndex:
    def __init__(self, db):
        self.db=db
        self.nodes={}
        self.keys=defaultdict(lambda:defaultdict(set))
        self.normalized_keys=defaultdict(lambda:defaultdict(set))
        self.children=defaultdict(dict)
        self.parents=defaultdict(set)
        for r in db.execute("""
            SELECT n.id,n.source_id,n.external_id,n.lexeme_id,l.lemma,l.normalized,l.pos
            FROM nodes n JOIN lexemes l ON l.id=n.lexeme_id
            WHERE n.source_id IN (?,?) ORDER BY n.id
        """,(UDER,MORPHY)):
            n=Node(*r)
            self.nodes[n.id]=n
            self.keys[n.key][n.source].add(n.id)
            self.normalized_keys[n.normalized,n.pos][n.source].add(n.id)
        self.edge_count=0
        for source,a,b,kind in db.execute("""
            SELECT source_id,parent_id,child_id,raw_kind FROM native_edges
            WHERE source_id IN (?,?) ORDER BY source_id,parent_id,child_id,raw_kind
        """,(UDER,MORPHY)):
            if a==b or a not in self.nodes or b not in self.nodes:
                raise ValueError("invalid native sibling edge")
            if self.nodes[a].source!=source or self.nodes[b].source!=source:
                raise ValueError("cross-source native edge")
            self.children[a].setdefault(b,[]).append(kind)
            self.parents[b].add(a)
            self.edge_count+=1

    def topology(self):
        degrees=[len(c) for c in self.children.values()]
        return {"nodes":len(self.nodes),"edges":self.edge_count,
                "parent_count":len(degrees),"max_children":max(degrees,default=0),
                "sibling_witness_upper_bound":sum(d*(d-1)//2 for d in degrees),
                "collapsed_morphy_parents":sum(self.collapsed(p) for p in self.children)}

    def collapsed(self,parent):
        n=self.nodes[parent]
        # Unlike RC2, even multiple UDer IDs in the same historical
        # component are ambiguity evidence. Not a complete sense detector.
        return n.source==MORPHY and len(self.normalized_keys[n.normalized,n.pos].get(UDER,()))>1

    @lru_cache(maxsize=16384)
    def child_keys(self,parent):
        return frozenset(self.nodes[i].key for i in self.children.get(parent,{}))

    def corroboration(self,parent,a,b):
        n=self.nodes[parent]
        other=MORPHY if n.source==UDER else UDER
        keys={self.nodes[a].key,self.nodes[b].key}
        # Require the SAME parent and BOTH children in one other native
        # identity. Never infer support from two unrelated sense records.
        return sorted(i for i in self.keys[n.key].get(other,())
                      if not self.collapsed(i) and keys<=self.child_keys(i))

    @lru_cache(maxsize=4096)
    def endpoints(self,surface):
        return tuple(r[0] for r in self.db.execute("""
            SELECT n.id FROM surface_forms s JOIN nodes n ON n.lexeme_id=s.lexeme_id
            WHERE s.surface=? AND n.source_id IN (?,?) ORDER BY n.id
        """,(normalize(surface),UDER,MORPHY)))

    @lru_cache(maxsize=8192)
    def forms(self,lexeme):
        return tuple(r[0] for r in self.db.execute(
            "SELECT surface FROM surface_forms WHERE lexeme_id=? ORDER BY surface",(lexeme,)))

    def witnesses(self,surface,*,max_witnesses=100_000):
        """One reverse step and one forward step from ORIGINAL endpoints."""
        out=defaultdict(list)
        count=0
        for a in self.endpoints(surface):
            for parent in sorted(self.parents.get(a,())):
                for b in sorted(self.children[parent]):
                    if a==b or self.nodes[a].key==self.nodes[b].key:
                        continue
                    count+=1
                    if count>max_witnesses:
                        raise ValueError("sibling witness budget exceeded")
                    out[b].append((a,parent,b))
        return out

    def modes(self,witness):
        a,p,b=witness
        parent=self.nodes[p]
        verb=parent.pos=="VERB"
        mixed=self.nodes[a].pos!=self.nodes[b].pos
        guarded=not self.collapsed(p)
        corroborated=guarded and bool(self.corroboration(p,a,b))
        result={"all_siblings"}
        if verb:
            result.add("verb_siblings")
            if parent.source==UDER:
                result.add("uder_verb_siblings")
        if guarded:
            result.add("guarded_siblings")
            if verb or mixed:
                result.add("guarded_verb_or_mixed")
        if corroborated:
            result.add("corroborated_siblings")
        if (parent.source==UDER and verb) or corroborated:
            result.add("guarded_hybrid")
        return result

    def project(self,surface):
        """Return full additional surface sets, with witness IDs by mode.

        No output node or surface is fed into another lookup. A lexical
        node can be shared by different senses, but only its original
        source-native parents are considered here.
        """
        nodes={mode:defaultdict(list) for mode in POLICIES}
        for b,witnesses in self.witnesses(surface).items():
            for witness in witnesses:
                for mode in self.modes(witness):
                    nodes[mode][b].append(witness)
        projected={}
        for mode,by_node in nodes.items():
            lexemes={self.nodes[b].lexeme_id for b in by_node}
            projected[mode]={"surfaces":{s for lexeme in lexemes for s in self.forms(lexeme)},
                             "nodes":by_node,"lexemes":len(lexemes)}
        return projected

    def describe(self,witness):
        a,p,b=witness
        return {"left":self.nodes[a].label(),"parent":self.nodes[p].label(),
                "right":self.nodes[b].label(),"left_rules":self.children[p][a],
                "right_rules":self.children[p][b],
                "collapsed_parent":self.collapsed(p),
                "corroborating_parents":[self.nodes[i].label()
                                         for i in self.corroboration(p,a,b)]}


def _summary(rows):
    categories=defaultdict(list)
    for row in rows:
        categories[row.get("category","required")].append(row)
    changes=[r for r in rows if r["actual"]!=r["baseline"]]
    return {"matcher":metrics(rows),
            "categories":{k:metrics(v) for k,v in sorted(categories.items())},
            "recovered_positive":sum(r["expected"] is True and r["actual"] for r in changes),
            "new_false_positive":sum(r["expected"] is False and r["actual"] for r in changes),
            "optional_changes":sum(r["expected"] is None for r in changes),
            "lost_positive":sum(r["expected"] is True and not r["actual"] for r in changes),
            "changes":changes}


def compare_siblings(matcher,index,datasets, *, policies=POLICIES):
    """Compare exact RC3 candidates plus proposed sibling surface expansion.

    This is an offline projection using actual persisted nodes/forms and
    the real baseline matcher, not a rebuilt or activated RC4 lexicon.
    """
    targets=defaultdict(list)
    for name,cases in datasets.items():
        for case in cases:
            if case.get("language","ru")=="ru":
                targets[case["target"]].append((name,case))
    rows={mode:defaultdict(list) for mode in ("baseline",*policies)}
    breadth={mode:{} for mode in rows}
    for target,items in sorted(targets.items()):
        baseline=matcher.candidates(MatchTarget("ru",target,"","X"))
        projection=index.project(target)
        baseline_keys=set(baseline)
        breadth["baseline"][target]={"count":len(baseline_keys),"added":0,"endpoint_lexemes":0}
        for mode,value in projection.items():
            added=value["surfaces"]-baseline_keys
            breadth[mode][target]={"count":len(baseline_keys)+len(added),
                                   "added":len(added),"endpoint_lexemes":value["lexemes"]}
        for name,case in items:
            key=normalize(case["guess"])
            actual=key in baseline
            common={**case,"baseline":actual}
            rows["baseline"][name].append({**common,"actual":actual})
            for mode,value in projection.items():
                changed=not actual and key in value["surfaces"]
                row={**common,"actual":actual or changed}
                if changed:
                    # Keep every distinct exact endpoint witness; no
                    # shortest-path substitution or guessed lemma.
                    endpoints=set(index.endpoints(key))
                    witnesses={w for b,ws in value["nodes"].items() if b in endpoints for w in ws}
                    if not witnesses:
                        raise ValueError("projected surface lacks endpoint witness")
                    row["witnesses"]=[index.describe(w) for w in sorted(witnesses)]
                rows[mode][name].append(row)
    result={}
    for mode,by_dataset in rows.items():
        counts=[v["count"] for v in breadth[mode].values()]
        increments=[v["added"] for v in breadth[mode].values()]
        scored={name:_summary(items) for name,items in sorted(by_dataset.items())}
        triads=homonym_triads(by_dataset.get("family-stress-v1.json",[]))
        # Stress directions deliberately paired; preserve other historical
        # one-direction-only cases without inventing their reverse labels.
        stress=by_dataset.get("family-stress-v1.json",[])
        directions={(r["guess"],r["target"]):r["actual"] for r in stress}
        asymmetry=sum(value!=directions.get((b,a),value) for (a,b),value in directions.items())//2
        result[mode]={"datasets":scored,"homonym_triads":triads,"stress_asymmetric_pairs":asymmetry,
                      "breadth":{"targets":len(counts),"p50":percentile(counts,.5),
                                 "p95":percentile(counts,.95),"p99":percentile(counts,.99),
                                 "max":max(counts,default=0),"total_added":sum(increments),
                                 "max_added":max(increments,default=0),
                                 "largest_additions":sorted(breadth[mode].items(),
                                    key=lambda item:(-item[1]["added"],item[0]))[:20]}}
    return {"scope":"shadow_projection","topology":index.topology(),"policies":result}
