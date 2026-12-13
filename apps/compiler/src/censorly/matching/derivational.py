"""Derivational gameplay matcher, isolated from the semantic matcher.

No synonyms, manual positive pairs, embeddings, aliases, root heuristics,
or cross-source graph traversal. Direct relations plus bounded ancestor /
descendant paths in source-ID-aware UDer. MorphyNet is direct only.
"""
from functools import lru_cache

from ..normalization import normalize
from ..lexicon.wordformation import UDER,morph_source
from .engine import Evidence,Step

VERSION="derivation-v3"

class DerivationalMatcher:
    def __init__(self,graph,forms=None,*,max_depth=2):
        if max_depth not in (1,2):
            raise ValueError("derivation depth must be 1 or 2")
        self.graph=graph
        self.forms=forms
        self.max_depth=max_depth
        self.source_ids={row[0] for row in graph.db.execute("SELECT id FROM sources")}
        self.has_graph=bool(graph.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='derivation_nodes'").fetchone())

    def require_language(self,language):
        if language not in ("ru","en"):
            raise ValueError("unsupported language")
        choices={morph_source(language)}|({UDER} if language=="ru" else set())
        if not self.has_graph or not choices & self.source_ids:
            raise ValueError(f"missing native wordformation data for {language}; run import-wordformation")

    @lru_cache(maxsize=32768)
    def _nodes(self,source,lemma,pos):
        return tuple(r[0] for r in self.graph.db.execute(
            "SELECT node_id FROM derivation_nodes WHERE source_id=? AND normalized=? AND pos=? ORDER BY node_id",
            (source,lemma,pos)))

    @lru_cache(maxsize=32768)
    def _neighbors(self,source,node,direction):
        a,b=("parent_id","child_id") if direction=="down" else ("child_id","parent_id")
        return tuple((r[0],r[1],r[2],r[3]) for r in self.graph.db.execute(f"""
            SELECT DISTINCT n.node_id,n.normalized,n.pos,e.raw_kind
            FROM derivation_edges e JOIN derivation_nodes n
              ON n.source_id=e.source_id AND n.node_id=e.{b}
            WHERE e.source_id=? AND e.{a}=? ORDER BY n.node_id,e.raw_kind
        """,(source,node)))

    @lru_cache(maxsize=32768)
    def _walk(self,source,node):
        result={}
        depth=self.max_depth if source==UDER else 1
        for direction in ("up","down"):
            frontier=[(node,())]
            for _ in range(depth):
                next_frontier=[]
                for current,path in frontier:
                    for other,lemma,pos,raw in self._neighbors(source,current,direction):
                        if other==node or any(s.destination==other for s in path):
                            continue
                        steps=path+(Step("derivation",current,other,source),)
                        key=(lemma,pos)
                        if key not in result or len(steps)<len(result[key][0]):
                            result[key]=(steps,raw)
                        next_frontier.append((other,steps))
                frontier=next_frontier
        return result

    @lru_cache(maxsize=32768)
    def _forms(self,language,lemma,pos):
        values={lemma}
        if self.forms:
            values.update(normalize(v) for v in self.forms(language,lemma,pos))
        return tuple(sorted(values-{""}))

    @lru_cache(maxsize=16384)
    def _related(self,language,lemma,pos):
        result={}
        sources=([UDER] if language=="ru" else [])+[morph_source(language)]
        for source in sources:
            if source not in self.source_ids or not self.has_graph:
                continue
            starts=self._nodes(source,lemma,pos)
            if not starts:
                continue
            # Multiple original nodes with the same spelling/POS are not
            # interchangeable. Only relations common to all survive.
            groups=[self._walk(source,node) for node in starts]
            keys=set(groups[0]).intersection(*(set(g) for g in groups[1:]))
            for key in sorted(keys):
                steps,raw=groups[0][key]
                old=result.get(key)
                if old is None or len(steps)<len(old[0]):
                    result[key]=(steps,raw)
        return tuple((key,*value) for key,value in sorted(result.items()))

    def candidates(self,target):
        exact,lemma=normalize(target.text),normalize(target.lemma)
        if not exact or not lemma:
            raise ValueError("invalid target")
        result={form:Evidence("inflection",form) for form in {lemma,*(normalize(v) for v in target.forms)}-{""}}
        result[exact]=Evidence("exact",exact)
        # Foreign/proper-name and non-lexical POS remain exact/inflection only.
        if target.language in {"ru","en"} and target.pos in {"NOUN","VERB","ADJ","ADV","NUM"}:
            for (related,pos),steps,raw in self._related(target.language,lemma,target.pos):
                for form in self._forms(target.language,related,pos):
                    ev=Evidence("derivation",form,steps,steps[0].source,raw)
                    previous=result.get(form)
                    if previous is None or (previous.kind=="derivation" and len(steps)<len(previous.path)):
                        result[form]=ev
        return dict(sorted(result.items()))

    def match(self,guess,target):
        return self.candidates(target).get(normalize(guess))
