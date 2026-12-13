"""RC5 wave 1: independent dictionary pair projection; never production."""
from collections import defaultdict, Counter
from functools import lru_cache

from .family_audit import DSU
from .wordformation import _uder, _morphynet
from ..normalization import normalize

class SourceGraph:
    def __init__(self, nodes, edges):
        self.nodes = nodes
        self.keys = defaultdict(set)
        self.words = defaultdict(set)
        self.up = defaultdict(set)
        self.down = defaultdict(set)
        ids = {n:i for i,n in enumerate(sorted(nodes))}
        dsu = DSU(len(ids))
        for n, (lemma, normalized, pos) in nodes.items():
            self.keys[(normalize(lemma), pos)].add(n)
            self.words[normalize(lemma)].add(n)
        for a,b,_ in edges:
            if a not in nodes or b not in nodes or a == b:
                raise ValueError("invalid native edge")
            self.up[b].add(a)
            self.down[a].add(b)
            dsu.union(ids[a],ids[b])
        self.component = {n:dsu.find(i) for n,i in ids.items()}
        self.sizes = Counter(self.component.values())
        self.stats = {"nodes":len(nodes),"edges":len({(a,b) for a,b,_ in edges}),
                      "components":len(self.sizes),"max_component":max(self.sizes.values(),default=0)}

    @classmethod
    def uder(cls,path):
        nodes,edges,_ = _uder(path)
        return cls(nodes,edges)

    @classmethod
    def morphynet(cls,path):
        nodes,edges,_ = _morphynet(path)
        return cls(nodes,edges)

    def endpoints(self,word,analyses):
        ids = set(self.words.get(normalize(word), ()))
        for lemma,pos in analyses:
            ids.update(self.keys.get((normalize(lemma),pos), ()))
        return ids

    def evidence(self,left,right):
        """One source only, fixed native IDs, no surface-to-surface chaining."""
        shared=left & right
        direct=set()
        chain=set()
        siblings=set()
        radius2=set()
        for a in sorted(left):
            for b in sorted(right):
                if a==b:
                    continue
                au,ad=self.up.get(a,set()),self.down.get(a,set())
                bu,bd=self.up.get(b,set()),self.down.get(b,set())
                if b in au or b in ad:
                    direct.add((a,b))
                if (ad & bu) or (au & bd):
                    chain.add((a,b))
                if au & bu:
                    siblings.add((a,b))
                if (au|ad) & (bu|bd):
                    radius2.add((a,b))
        tree=bool({self.component[n] for n in left} & {self.component[n] for n in right})
        return {"covered":bool(left and right),"same":bool(shared),
                "direct":bool(direct),"chain2":bool(chain),"siblings":bool(siblings),
                "radius2":bool(radius2),"tree":tree,
                "witnesses":{"direct":sorted(direct)[:5],"chain2":sorted(chain)[:5],
                             "siblings":sorted(siblings)[:5]}}

def policies(d,b,m,known,rc3,rc4=None):
    """Fixed policies. Unknown dictionary coverage does not count as a veto."""
    d1=d["direct"] or d["same"]
    d2=d1 or d["chain2"] or d["siblings"]
    b2=b["same"] or b["direct"] or b["chain2"] or b["siblings"]
    m1=m["same"] or m["direct"]
    out={
        "known_only":known,
        "rc3":rc3,
        "derinet_direct":known or d1,
        "derinet_chain2":known or d1 or d["chain2"],
        "derinet_siblings":known or d1 or d["siblings"],
        "derinet_radius2":known or d1 or d["radius2"],
        "derinet_tree":known or d["tree"],
        "derivbase_radius2":known or b["same"] or b["direct"] or b["radius2"],
        "derivbase_tree":known or b["tree"],
        "morphynet_direct":known or m1,
        "derinet_morphynet":known or d2 or m1,
        "derivbase_morphynet":known or b2 or m1,
        "derinet_cross_source_support":known or (d2 and (b2 or m1)),
        "rc3_plus_derinet_direct":rc3 or d1 or known,
        "rc3_plus_derinet_bounded":rc3 or d2 or known,
        "rc3_supported_when_covered":known or (rc3 and (not d["covered"] or d2)),
    }
    if rc4 is not None:
        out["rc4"]=rc4
        out["rc4_plus_derinet_bounded"]=rc4 or d2 or known
    return out
