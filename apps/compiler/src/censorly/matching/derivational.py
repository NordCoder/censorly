"""Derivational gameplay matcher, isolated from the semantic matcher.

No synonyms, manual positive pairs, embeddings, aliases, root heuristics,
or cross-source graph traversal. Direct relations plus bounded ancestor /
descendant paths in source-ID-aware UDer. MorphyNet is direct only.
"""
from functools import lru_cache

from ..normalization import normalize
from ..lexicon.wordformation import UDER,ASPECT,morph_source
from .engine import Evidence,Step

VERSION="derivation-v3.1"

class DerivationalMatcher:
    def __init__(self,graph,forms=None,*,max_depth=1):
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

    def native_paths(self, source, node, depth, *, allow_shared_base=False, max_states=None):
        """One shortest witness per endpoint and direction pattern.

        The production policy and diagnostic experiments use the same
        source-ID traversal. Optional shared-base paths go up then down,
        never down then up. No normalized-spelling joins between sources.
        """
        if not 1<=depth<=4:
            raise ValueError("invalid native graph depth")
        result={}
        frontier=[(node,(),frozenset({node}))]
        expanded=0
        for _ in range(depth):
            next_frontier=[]
            for current,path,seen in frontier:
                if not path:
                    directions=("up","down")
                elif path[-1]["direction"]=="down":
                    directions=("down",)
                else:
                    directions=("up","down") if allow_shared_base else ("up",)
                for direction in directions:
                    for other,lemma,pos,raw in self._neighbors(source,current,direction):
                        if other in seen:
                            continue
                        expanded+=1
                        if max_states is not None and expanded>max_states:
                            return None
                        steps=path+({"from":current,"to":other,"lemma":lemma,"pos":pos,
                                     "direction":direction,"relation":raw},)
                        pattern=tuple(step["direction"] for step in steps)
                        result.setdefault((lemma,pos,pattern),steps)
                        next_frontier.append((other,steps,seen|{other}))
            frontier=next_frontier
        return result

    @lru_cache(maxsize=32768)
    def _walk(self,source,node):
        result={}
        depth=self.max_depth if source==UDER else 1
        for (lemma,pos,_),path in self.native_paths(source,node,depth).items():
            steps=tuple(Step("derivation",edge["from"],edge["to"],source) for edge in path)
            key=(lemma,pos)
            if key not in result or len(steps)<len(result[key][0]):
                result[key]=(steps,path[-1]["relation"])
        return result

    @lru_cache(maxsize=32768)
    def _forms(self,language,lemma,pos):
        values={lemma}
        if self.forms:
            values.update(normalize(v) for v in self.forms(language,lemma,pos))
        return tuple(sorted(values-{""}))

    @lru_cache(maxsize=32768)
    def _aspect(self,lemma):
        if ASPECT not in self.source_ids:
            return ()
        result=[]
        for node in self._nodes(ASPECT,lemma,"VERB"):
            for (other,pos),(steps,raw) in self._walk(ASPECT,node).items():
                if pos=="VERB":
                    result.append((other,tuple(Step("aspect",s.origin,s.destination,s.source) for s in steps)))
        return tuple(sorted(result,key=lambda r:r[0]))

    def _morph_edges(self,lemma,pos,direction):
        source=morph_source("ru")
        starts=self._nodes(source,lemma,pos) if source in self.source_ids else ()
        if len(starts)!=1:
            return ()
        return tuple((other,word,other_pos,raw,Step("derivation",starts[0],other,source))
                     for other,word,other_pos,raw in self._neighbors(source,starts[0],direction))

    def _aspect_candidates(self,lemma,pos):
        """One reciprocal aspect bridge, not arbitrary cross-source paths.

        Accept aspect variants of a direct MorphyNet edge. The sole longer
        path is directional prefix(V,V) + aspect(V,V) + suffix(V,N)
        or its inverse. No sibling traversal.
        """
        result={}
        initial_pos=pos
        def add(word,pos,steps,raw):
            if (word,pos)==(lemma,initial_pos):
                return
            key=(word,pos)
            old=result.get(key)
            if old is None or len(steps)<len(old[0]):
                result[key]=(steps,raw)
        if pos=="VERB":
            for variant,bridge in self._aspect(lemma):
                add(variant,"VERB",bridge,"reciprocal aspect pair")
                for direction in ("up","down"):
                    for _,word,other_pos,raw,step in self._morph_edges(variant,"VERB",direction):
                        add(word,other_pos,bridge+(step,),raw)
        for direction in ("up","down"):
            for _,word,other_pos,raw,first in self._morph_edges(lemma,pos,direction):
                if other_pos!="VERB":
                    continue
                for variant,bridge in self._aspect(word):
                    add(variant,"VERB",(first,)+bridge,raw)
                    forward=direction=="down" and pos=="VERB" and raw.startswith("prefix:")
                    reverse=direction=="up" and pos=="NOUN" and raw.startswith("suffix:")
                    if not (forward or reverse):
                        continue
                    for _,end,end_pos,last_raw,last in self._morph_edges(variant,"VERB",direction):
                        if (forward and end_pos=="NOUN" and last_raw.startswith("suffix:")) or (
                                reverse and end_pos=="VERB" and last_raw.startswith("prefix:")):
                            add(end,end_pos,(first,)+bridge+(last,),raw+"; reciprocal aspect; "+last_raw)
        return result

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
        if language=="ru" and ASPECT in self.source_ids:
            for key,value in self._aspect_candidates(lemma,pos).items():
                if key not in result or len(value[0])<len(result[key][0]):
                    result[key]=value
        # A spelling-only supplement must not invent a relation for a
        # multi-ID target. However a DIRECT relation attested independently
        # by MorphyNet and at least one original UDer ID is retained: isolated
        # or differently annotated duplicate nodes need not erase it.
        if language=="ru" and UDER in self.source_ids:
            starts=self._nodes(UDER,lemma,pos)
            if len(starts)>1:
                groups=[self._walk(UDER,node) for node in starts]
                allowed=set(groups[0]).intersection(*(set(g) for g in groups[1:]))
                direct_native={key for group in groups for key,value in group.items() if len(value[0])==1}
                direct_supplement={
                    (word,other_pos)
                    for direction in ("up","down")
                    for _,word,other_pos,_,_ in self._morph_edges(lemma,pos,direction)
                }
                allowed |= direct_native & direct_supplement
                result={key:value for key,value in result.items() if key in allowed}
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
