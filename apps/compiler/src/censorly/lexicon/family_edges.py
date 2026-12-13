"""RC4.5: full-graph edge support and closure quarantine experiments.

Evidence is collected before evaluation and never depends on corpus labels.
A missing dictionary link is unknown, not an asserted negative. Strict
policies deliberately measure the cost of requiring positive evidence.
The production RC3 snapshot remains immutable.
"""
from collections import Counter, defaultdict
from types import SimpleNamespace
from functools import lru_cache

from ..normalization import normalize
from ..matching import MatchTarget
from ..compilation.acceptance import metrics
from .family_siblings import SiblingIndex
from .family_branches import BranchEvidence, spelling
from .family_candidates import guarded_endpoint_families
from .family_stress import Witnesses, percentile, homonym_triads


POLICIES = ("direct_only", "quarantine", "supported_closure", "strong_closure")
CROSS = 1
WIKI_ANY = 2
WIKI_RECIPROCAL = 4


def lexical_key(node):
    # No ё folding in evidence alignment; normalization is for lookup only.
    return spelling(node.lemma), node.pos


def lexical_pair(a,b):
    return tuple(sorted((lexical_key(a),lexical_key(b))))


class EdgeResearch:
    def __init__(self,index,evidence):
        self.index=index
        self.evidence=evidence
        self.native_ids=sorted(index.nodes)
        self.node_index={ident:i for i,ident in enumerate(self.native_ids)}
        nodes=[index.nodes[i] for i in self.native_ids]
        by_source=defaultdict(list)
        by_key=defaultdict(lambda:defaultdict(list))
        for i,node in enumerate(nodes):
            by_source[node.source].append(i)
            by_key[node.normalized,node.pos][node.source].append(i)
        edges=[]
        sources=defaultdict(set)
        for parent,children in sorted(index.children.items()):
            for child,kinds in sorted(children.items()):
                a,b=self.node_index[parent],self.node_index[child]
                source=nodes[a].source
                key=lexical_pair(nodes[a],nodes[b])
                sources[key].add(source)
                edges.extend((source,a,b,kind) for kind in sorted(kinds))
        self.graph=SimpleNamespace(nodes=nodes,by_source=by_source,by_key=by_key,edges=edges)
        self.support={}
        self.counts=Counter()
        self.by_source=defaultdict(Counter)
        self.by_rule=defaultdict(Counter)
        self.adj=defaultdict(set)
        for source,a,b,kind in edges:
            key=lexical_pair(nodes[a],nodes[b])
            if key not in self.support:
                left,right=nodes[a],nodes[b]
                forward=self.has_link(left,right)
                reverse=self.has_link(right,left)
                self.support[key]=(CROSS if len(sources[key])>1 else 0) | (
                    WIKI_ANY if forward or reverse else 0) | (
                    WIKI_RECIPROCAL if forward and reverse else 0)
            flags=self.support[key]
            self.adj[a].add(b)
            self.adj[b].add(a)
            for counts in (self.counts,self.by_source[source],self.by_rule[(source,kind.split(":")[0] if ":" in kind else self.uder_process(kind))]):
                counts["edges"]+=1
                counts["cross_native"]+=bool(flags&CROSS)
                counts["wiki_any"]+=bool(flags&WIKI_ANY)
                counts["wiki_reciprocal"]+=bool(flags&WIKI_RECIPROCAL)
                counts["unknown"]+=not bool(flags)
        # Source links are consulted for edge support only; never added to
        # the graph here. MorphyNet and Wiktionary have correlated lineage.

    @staticmethod
    def uder_process(kind):
        return next((v for v in kind.split("&") if v.startswith("Process=")),"other")

    def has_link(self,left,right):
        return any(spelling(right.lemma) in links
                   for _,links in self.evidence.records(left.lemma,left.pos))

    def flags(self,a,b):
        return self.support.get(lexical_pair(self.graph.nodes[a],self.graph.nodes[b]),0)

    def report(self):
        return {"native_nodes":len(self.graph.nodes),"distinct_lexical_pairs":len(self.support),
                "edge_support":dict(self.counts),
                "by_source":{k:dict(v) for k,v in sorted(self.by_source.items())},
                "by_rule":[{"source":s,"rule":r,**dict(v)} for (s,r),v in sorted(self.by_rule.items())]}

    def projection(self,mode):
        if mode not in ("control",*POLICIES):
            raise ValueError("unknown edge policy")
        if mode=="direct_only":
            return EdgeProjection(self,None,None,True,{"retained_edges":len(self.graph.edges)})
        if mode=="control":
            edges=self.graph.edges
        elif mode=="strong_closure":
            edges=[e for e in self.graph.edges if self.flags(e[1],e[2])&(CROSS|WIKI_RECIPROCAL)]
        else:
            edges=[e for e in self.graph.edges if self.flags(e[1],e[2])&(CROSS|WIKI_ANY)]
        graph=SimpleNamespace(**{**vars(self.graph),"edges":edges})
        membership,families,stats=guarded_endpoint_families(graph)
        return EdgeProjection(self,membership,families,mode=="quarantine",
                              {**stats,"retained_edges":len(edges),"excluded_edges":len(self.graph.edges)-len(edges)})


class EdgeProjection:
    def __init__(self,research,membership,families,direct,stats):
        self.research=research
        self.membership=membership
        self.families=families
        self.direct=direct
        self.stats=stats

    def surfaces(self,target):
        r=self.research
        starts={r.node_index[i] for i in r.index.endpoints(target)}
        nodes=set(starts)
        if self.membership is not None:
            family_ids={f for i in starts for f in self.membership[i]}
            nodes.update(i for f in family_ids for i in self.families[f])
        if self.direct:
            nodes.update(j for i in starts for j in r.adj.get(i,()))
        # Direct/filtered expansions are independent. In particular, a
        # quarantined edge never enters the composed graph or feeds another
        # direct lookup.
        lexemes={r.graph.nodes[i].lexeme_id for i in nodes}
        return {s for ident in lexemes for s in r.index.forms(ident)}


def summarize(rows):
    changes=[r for r in rows if r["actual"]!=r["baseline"]]
    groups=defaultdict(list)
    for r in rows:
        groups[r.get("category","required")].append(r)
    return {"matcher":metrics(rows),
            "categories":{k:metrics(v) for k,v in sorted(groups.items())},
            "removed_false_positive":sum(r["expected"] is False for r in changes),
            "lost_positive":sum(r["expected"] is True for r in changes),
            "optional_changes":sum(r["expected"] is None for r in changes),
            "changes":changes}


def compare_edges(matcher,lexicon,store,known_forms,datasets):
    index=SiblingIndex(lexicon.db)
    research=EdgeResearch(index,BranchEvidence(store))
    targets=defaultdict(list)
    for name,cases in datasets.items():
        for case in cases:
            if case.get("language","ru")=="ru":
                targets[case["target"]].append((name,case))
    # Baseline sets use the actual materialized snapshot and matcher.
    # Known inflection must survive even when FamilyMatcher labels an
    # overlapping answer as 'family' rather than 'inflection'.
    baseline={}
    for target in sorted(targets):
        family=set(lexicon.family_surfaces(target))
        independent={normalize(target)}|{normalize(s) for s in known_forms(target)}
        independent.discard("")
        actual=set(matcher.candidates(MatchTarget("ru",target,"","X")))
        if actual!=family|independent:
            raise ValueError("baseline relation differs from actual matcher")
        baseline[target]=(family,independent,actual)
    witness=Witnesses(lexicon)

    @lru_cache(maxsize=1024)
    def explain(a,b):
        proof=witness.explain(a,b)
        # Annotate actual native paths, including in-family witnesses.
        # These are examples of paths, not an exhaustive cut certificate.
        for path in list(proof["native_paths"].values())+[f["within_family"] for f in proof["shared_families"]]:
            for e in path["edges"]:
                x=research.node_index[e["from"]["id"]]
                y=research.node_index[e["to"]["id"]]
                flags=research.flags(x,y)
                e["support"]={"cross_native":bool(flags&CROSS),"wiki_any":bool(flags&WIKI_ANY),
                              "wiki_reciprocal":bool(flags&WIKI_RECIPROCAL)}
        return proof

    report={}
    for mode in ("control",*POLICIES):
        projection=research.projection(mode)
        rows=defaultdict(list)
        breadth={}
        outside_baseline=0
        for target,items in sorted(targets.items()):
            family,independent,actual=baseline[target]
            candidate=projection.surfaces(target)
            if mode=="control" and candidate!=family:
                raise ValueError("rebuilt RC3 control differs for a materialized target")
            outside_baseline+=len(candidate-family)
            # Strictly subtractive comparison: a recomputed homonym guard
            # or new component shape cannot silently introduce answers.
            retained=(candidate&family)|independent
            if not retained<=actual:
                raise ValueError("subtractive policy added a candidate")
            breadth[target]={"count":len(retained),"removed":len(actual-retained)}
            for name,case in items:
                key=normalize(case["guess"])
                before,after=key in actual,key in retained
                row={**case,"baseline":before,"actual":after}
                if before!=after:
                    row["baseline_witness"]=explain(*sorted((normalize(target),key)))
                rows[name].append(row)
        counts=[v["count"] for v in breadth.values()]
        stress=rows.get("family-stress-v1.json",[])
        directions={(r["guess"],r["target"]):r["actual"] for r in stress}
        report[mode]={"datasets":{name:summarize(items) for name,items in sorted(rows.items())},
            "topology":projection.stats,"homonym_triads":homonym_triads(stress),
            "stress_asymmetric_pairs":sum(v!=directions.get((b,a),v) for (a,b),v in directions.items())//2,
            "breadth":{"targets":len(counts),"p50":percentile(counts,.5),"p95":percentile(counts,.95),
                "p99":percentile(counts,.99),"max":max(counts,default=0),
                "total_removed":sum(v["removed"] for v in breadth.values()),
                "outside_baseline_suppressed":outside_baseline,
                "largest_reductions":sorted(breadth.items(),key=lambda x:(-x[1]["removed"],x[0]))[:20]}}
        del projection
    return {"scope":"subtractive_full_graph_shadow","edge_evidence":research.report(),"policies":report}
