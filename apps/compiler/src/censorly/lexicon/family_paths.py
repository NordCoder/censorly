"""RC4.2: bounded typed paths on actual native nodes, for shadow evaluation.

Aspect data remains separate from derivation edges. No union, no recursive
expansion of accepted endpoints, no label-driven decisions.
"""
from collections import Counter, defaultdict
from .family_siblings import SiblingIndex
from .family_audit import UDER, MORPHY, ASPECT


POLICIES = ("prefix_chain", "prefix_fork", "verb_bridge",
            "aspect_direct", "aspect_derivatives", "typed_union")

# A step is (direction, constraint). Reversals are explicit and symmetric.
TEMPLATES = {
    "prefix_chain": (
        (("down","conversion"),("down","prefix"),("down","conversion")),
        (("up","conversion"),("up","prefix"),("up","conversion")),
    ),
    "prefix_fork": (
        (("up","conversion"),("down","prefix"),("down","conversion")),
        (("up","conversion"),("up","prefix"),("down","conversion")),
    ),
    "verb_bridge": (
        (("up","conversion"),("down","verb"),("down","conversion")),
        (("up","conversion"),("up","verb"),("down","conversion")),
    ),
    "aspect_direct": ((("aspect","aspect"),),),
    "aspect_derivatives": (
        (("aspect","aspect"),("down","conversion")),
        (("up","conversion"),("aspect","aspect")),
        (("up","conversion"),("aspect","aspect"),("down","conversion")),
    ),
}


def aspect_pairs(db):
    """Read only reciprocal pairs already validated by the pinned importer."""
    provenance=db.execute("SELECT id,version,license,url,sha256 FROM sources WHERE id=?",(ASPECT,)).fetchone()
    if provenance is None:
        raise ValueError("missing reciprocal aspect source")
    nodes={}
    for ident,lemma,normalized,pos in db.execute(
        "SELECT node_id,lemma,normalized,pos FROM derivation_nodes WHERE source_id=? ORDER BY node_id",(ASPECT,)
    ):
        if pos!="VERB" or not normalized:
            raise ValueError("invalid aspect node")
        nodes[ident]=normalized
    pairs=set()
    partners={}
    for a,b,kind in db.execute(
        "SELECT parent_id,child_id,raw_kind FROM derivation_edges WHERE source_id=? ORDER BY parent_id,child_id",(ASPECT,)
    ):
        if kind!="aspect:reciprocal" or a not in nodes or b not in nodes:
            raise ValueError("invalid aspect edge")
        x,y=nodes[a],nodes[b]
        if x==y or any(k in partners and partners[k]!=v for k,v in ((x,y),(y,x))):
            raise ValueError("ambiguous aspect pair")
        partners[x]=y
        partners[y]=x
        pairs.add(tuple(sorted((x,y))))
    if not pairs:
        raise ValueError("empty reciprocal aspect source")
    return sorted(pairs),dict(provenance)


def prefix_rule(source,kind):
    if source==UDER:
        return "Process=PFX" in kind.split("&")
    if source==MORPHY:
        return kind.startswith("prefix:") and bool(kind.removeprefix("prefix:"))
    return False


class TypedPathIndex(SiblingIndex):
    def __init__(self,db,pairs,provenance):
        super().__init__(db)
        self.aspect_provenance=provenance
        self.aspect=defaultdict(set)
        self.aspect_stats=Counter()
        for a,b in sorted(set(pairs)):
            self.aspect_stats["source_pairs"]+=1
            for source in (UDER,MORPHY):
                left=self.normalized_keys.get((a,"VERB"),{}).get(source,set())
                right=self.normalized_keys.get((b,"VERB"),{}).get(source,set())
                if len(left)!=1 or len(right)!=1:
                    self.aspect_stats["skipped_nonunique_or_missing"]+=1
                    continue
                x,y=next(iter(left)),next(iter(right))
                if self.collapsed(x) or self.collapsed(y):
                    self.aspect_stats["skipped_collapsed"]+=1
                    continue
                self.aspect[x].add(y)
                self.aspect[y].add(x)
                self.aspect_stats["aligned_source_pairs"]+=1

    def topology(self):
        return {**super().topology(),"aspect":dict(self.aspect_stats),
                "aspect_source":self.aspect_provenance}

    def steps(self,node,direction,constraint):
        if direction=="aspect":
            return [(other,("aspect:reciprocal",)) for other in sorted(self.aspect.get(node,()))]
        if direction=="down":
            adjacent=self.children.get(node,{})
        else:
            adjacent={parent:self.children[parent][node] for parent in self.parents.get(node,())}
        n=self.nodes[node]
        out=[]
        for other,kinds in sorted(adjacent.items()):
            m=self.nodes[other]
            if constraint=="conversion":
                if n.pos==m.pos:
                    continue
                selected=tuple(sorted(kinds))
            elif constraint=="prefix":
                if n.pos!=m.pos:
                    continue
                selected=tuple(k for k in sorted(kinds) if prefix_rule(n.source,k))
                if not selected:
                    continue
            elif constraint=="verb":
                if n.pos!="VERB" or m.pos!="VERB":
                    continue
                selected=tuple(sorted(kinds))
            else:
                raise ValueError("unknown typed path constraint")
            out.append((other,selected))
        return out

    def witnesses(self,surface,*,max_visits=500_000):
        return self.witnesses_from_nodes(self.endpoints(surface),max_visits=max_visits)

    def witnesses_from_nodes(self,starts,*,max_visits=500_000):
        """Generate exact endpoint paths. Intermediate identities are guarded.

        A visit is charged before exploring any candidate edge. Exceeding
        the limit rejects the experiment, never silently truncates answers.
        """
        out=defaultdict(set)
        visits=0
        def walk(policy,template,path,edges):
            nonlocal visits
            if len(edges)==len(template):
                if self.nodes[path[0]].key!=self.nodes[path[-1]].key:
                    out[path[-1]].add((policy,tuple(path),tuple(edges)))
                return
            direction,constraint=template[len(edges)]
            if edges and self.collapsed(path[-1]):
                return
            for other,kinds in self.steps(path[-1],direction,constraint):
                visits+=1
                if visits>max_visits:
                    raise ValueError("typed path visit budget exceeded")
                if other in path:
                    continue
                walk(policy,template,(*path,other),(*edges,(direction,constraint,kinds)))
        for start in sorted(set(starts)):
            for policy,templates in TEMPLATES.items():
                for template in templates:
                    walk(policy,template,(start,),())
        return out

    def project(self,surface):
        modes={mode:defaultdict(list) for mode in POLICIES}
        for node,paths in self.witnesses(surface).items():
            for witness in sorted(paths):
                policy=witness[0]
                modes[policy][node].append(witness)
                modes["typed_union"][node].append(witness)
        projected={}
        for mode,by_node in modes.items():
            lexemes={self.nodes[b].lexeme_id for b in by_node}
            projected[mode]={"surfaces":{s for lexeme in lexemes for s in self.forms(lexeme)},
                             "nodes":by_node,"lexemes":len(lexemes)}
        return projected

    def describe(self,witness):
        policy,nodes,edges=witness
        return {"policy":policy,"nodes":[self.nodes[i].label() for i in nodes],
                "edges":[{"direction":d,"constraint":c,"rules":list(kinds),
                           **({"evidence_source":ASPECT} if d=="aspect" else {})}
                         for d,c,kinds in edges]}
