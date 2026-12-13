"""Offline stress audit of the actual materialized matcher.

The corpus is authored independently of the outputs. Labels are diagnostic
product expectations, not claims about every historical etymology.
Do not import this module into the runtime or use labels to train rules.
"""
from collections import Counter, defaultdict, deque
from functools import lru_cache
import math
import re

from ..normalization import normalize
from ..matching import MatchTarget
from ..compilation.acceptance import assess_cases


CATEGORIES = frozenset({
    "inflection", "normalization", "alternation", "prefix_chain",
    "derivative_siblings", "aspect_reflexive", "substantivized",
    "loan_and_compound", "homonym_branches", "lookalike",
    "semantic_only", "ambiguous_surface",
})


def validate_corpus(cases):
    if not isinstance(cases,list) or not cases:
        raise ValueError("missing stress corpus")
    ids=set()
    pairs=defaultdict(list)
    for row in cases:
        if (not isinstance(row,dict) or not isinstance(row.get("id"),str)
                or row["id"] in ids or row.get("category") not in CATEGORIES
                or type(row.get("expected")) not in (bool,type(None))
                or "expected" not in row or not isinstance(row.get("pair"),str)
                or not isinstance(row.get("rationale"),str) or not row["rationale"].strip()
                or any(not isinstance(row.get(k),str) or not re.fullmatch(r"[А-Яа-яЁё]+(?:[-‐‑–—][А-Яа-яЁё]+)*",row[k])
                       for k in ("guess","target"))):
            raise ValueError("invalid or duplicate stress case")
        ids.add(row["id"])
        pairs[row["pair"]].append(row)
    keys=set()
    for pair,rows in pairs.items():
        if len(rows)!=2:
            raise ValueError("each pair requires both directions")
        a,b=rows
        if (a["guess"]!=b["target"] or a["target"]!=b["guess"]
                or any(a[k]!=b[k] for k in ("expected","category","rationale"))
                or a["id"]!=pair+"a" or b["id"]!=pair+"b"):
            raise ValueError("inconsistent reverse case")
        key=tuple(sorted((normalize(a["guess"]),normalize(a["target"]))))
        if key in keys:
            raise ValueError("duplicate normalized pair")
        keys.add(key)
    return dict(pairs)


def percentile(values,q):
    data=sorted(values)
    return data[max(0,math.ceil(q*len(data))-1)] if data else 0


class Witnesses:
    """Use actual materialized endpoint IDs and provenance, not guessed lemmas."""
    def __init__(self,lexicon):
        self.db=lexicon.db
        self.nodes={r["id"]:dict(r) for r in self.db.execute("""
            SELECT n.id,n.source_id,n.external_id,l.lemma,l.normalized,l.pos
            FROM nodes n JOIN lexemes l ON l.id=n.lexeme_id
        """)}
        self.adj=defaultdict(list)
        for r in self.db.execute("""
            SELECT source_id,parent_id,child_id,raw_kind FROM native_edges
            ORDER BY source_id,parent_id,child_id,raw_kind
        """):
            a,b=r["parent_id"],r["child_id"]
            self.adj[a].append((b,"down",r["raw_kind"]))
            self.adj[b].append((a,"up",r["raw_kind"]))

    @lru_cache(maxsize=4096)
    def endpoints(self,surface):
        return tuple(dict(r) for r in self.db.execute("""
            SELECT n.id,n.source_id,n.external_id,l.lemma,l.pos,s.provenance
            FROM surface_forms s JOIN nodes n ON n.lexeme_id=s.lexeme_id
            JOIN lexemes l ON l.id=n.lexeme_id WHERE s.surface=?
            ORDER BY n.source_id,n.external_id
        """,(normalize(surface),)))

    def path(self,starts,goals,allowed=None):
        starts=sorted(set(starts))
        goals=set(goals)
        if allowed is not None:
            starts=[i for i in starts if i in allowed]
            goals &= allowed
        if not starts or not goals:
            return {"status":"missing_endpoint","edges":[]}
        previous={i:None for i in starts}
        queue=deque(starts)
        while queue:
            node=queue.popleft()
            if node in goals:
                edges=[]
                while previous[node] is not None:
                    parent,direction,kind=previous[node]
                    edges.append({"from":self.nodes[parent],"to":self.nodes[node],
                                  "direction":direction,"kind":kind})
                    node=parent
                return {"status":"found","edges":list(reversed(edges))}
            for neighbor,direction,kind in self.adj.get(node,()):
                if neighbor in previous or (allowed is not None and neighbor not in allowed):
                    continue
                if len(previous)>=50_000:
                    return {"status":"search_budget","edges":[]}
                previous[neighbor]=(node,direction,kind)
                queue.append(neighbor)
        return {"status":"disconnected","edges":[]}

    def explain(self,guess,target):
        left,right=self.endpoints(guess),self.endpoints(target)
        a,b={r["id"] for r in left},{r["id"] for r in right}
        sources=sorted({r["source_id"] for r in left+right})
        native={source:self.path(
            [i for i in a if self.nodes[i]["source_id"]==source],
            [i for i in b if self.nodes[i]["source_id"]==source]) for source in sources}
        shared=[]
        for r in self.db.execute("""
            WITH left_f AS (
                SELECT DISTINCT m.family_id FROM surface_forms s
                JOIN nodes n ON n.lexeme_id=s.lexeme_id
                JOIN family_members m ON m.node_id=n.id WHERE s.surface=?
            ), right_f AS (
                SELECT DISTINCT m.family_id FROM surface_forms s
                JOIN nodes n ON n.lexeme_id=s.lexeme_id
                JOIN family_members m ON m.node_id=n.id WHERE s.surface=?
            )
            SELECT f.id,f.stable_key,f.source_id,f.kind,f.node_count
            FROM left_f JOIN right_f USING(family_id)
            JOIN families f ON f.id=left_f.family_id ORDER BY f.id
        """,(normalize(guess),normalize(target))):
            members={m[0] for m in self.db.execute(
                "SELECT node_id FROM family_members WHERE family_id=?",(r["id"],))}
            shared.append({**dict(r),"left_ids":sorted(a&members),"right_ids":sorted(b&members),
                           "within_family":self.path(a,b,members)})
        return {"guess_endpoints":left,"target_endpoints":right,
                "native_paths":native,"shared_families":shared}


def evidence_flags(evidence,rows):
    """Descriptive evidence dimensions; not automatic linguistic verdicts."""
    flags=set()
    left,right=evidence["guess_endpoints"],evidence["target_endpoints"]
    if not left or not right:
        flags.add("materialized_endpoint_missing")
    if any(len({(r["lemma"],r["pos"]) for r in side})>1 for side in (left,right)):
        flags.add("multiple_lexical_analyses")
    if any(r["provenance"]=="anchored_suffix" for r in (*left,*right)):
        flags.add("anchored_suffix_endpoint")
    if any(row["evidence"]=="inflection" and not row["family_only"] for row in rows):
        flags.add("inflection_fallback_only")
    native=evidence["native_paths"].values()
    found=[p["edges"] for p in native if p["status"]=="found"]
    if not found:
        flags.add("no_native_path_found")
    if any(p["status"]=="search_budget" for p in native):
        flags.add("witness_search_budget")
    if any(len(p)==0 for p in found):
        flags.add("same_native_node")
    if any(len(p)==1 for p in found):
        flags.add("direct_native_edge")
    if any(len(p)>=2 for p in found):
        flags.add("multi_edge_native_path")
    if len(found)>1:
        flags.add("multiple_source_paths")
    if len(found)==1:
        flags.add("single_source_path")
    if any(len({e["direction"] for e in p})>1 for p in found):
        flags.add("direction_change")
    if any(any(e["from"]["pos"]==e["to"]["pos"] for e in p) for p in found):
        flags.add("same_pos_edge")
    if any(any(e["from"]["pos"]!=e["to"]["pos"] for e in p) for p in found):
        flags.add("category_conversion")
    if any(any("PFX" in e["kind"] or e["kind"].startswith("prefix:") for e in p) for p in found):
        flags.add("prefix_edge")
    families=evidence["shared_families"]
    if any(f["node_count"]>2 for f in families):
        flags.add("component_expansion")
    if any(f["within_family"]["status"]=="disconnected" for f in families):
        flags.add("overlay_without_internal_path")
    if any(not row["actual"] for row in rows) and found:
        flags.add("native_path_not_accepted")
    if any(row["actual"] and row["expected"] is False for row in rows):
        flags.add("accepted_negative")
    return sorted(flags)


def homonym_triads(rows):
    """Derive bridge probes from independently authored pair expectations.

    An optional edge is not required to match. A known-negative leaf pair
    must remain separated even when both optional spokes are accepted.
    """
    lookup=defaultdict(list)
    neighbors=defaultdict(set)
    for row in rows:
        a,b=normalize(row["guess"]),normalize(row["target"])
        lookup[tuple(sorted((a,b)))].append(row)
        if row["expected"] is None and a!=b:
            neighbors[a].add(b)
            neighbors[b].add(a)
    out=[]
    from itertools import combinations
    for bridge,leaves in sorted(neighbors.items()):
        for a,b in combinations(sorted(leaves),2):
            negative=lookup.get((a,b),[])
            if not negative or any(r["expected"] is not False for r in negative):
                continue
            left=lookup[tuple(sorted((bridge,a)))]
            right=lookup[tuple(sorted((bridge,b)))]
            l=all(r["actual"] for r in left)
            r=all(row["actual"] for row in right)
            leak=any(row["actual"] for row in negative)
            out.append({"bridge":bridge,"left":a,"right":b,"left_matches":l,"right_matches":r,
                        "descendant_leak":leak,
                        "status":"leak" if leak else "isolated" if l and r else "incomplete_spokes"})
    return out


def audit_stress(matcher,cases):
    pairs=validate_corpus(cases)
    report=assess_cases(matcher,cases)
    by_id={r["id"]:r for r in report["rows"]}
    witness=Witnesses(matcher.lexicon)
    anomalies=[]
    flags=Counter()
    categories=defaultdict(Counter)
    ambiguous=[]
    for pair,items in pairs.items():
        a,b=(by_id[r["id"]] for r in items)
        if a["expected"] is None:
            ambiguous.append({"pair":pair,"guess":a["guess"],"target":a["target"],
                              "forward":a["actual"],"reverse":b["actual"]})
        asymmetric=a["actual"]!=b["actual"]
        wrong=[r for r in (a,b) if r["expected"] is not None and r["actual"]!=r["expected"]]
        if not wrong and not asymmetric:
            continue
        evidence=witness.explain(a["guess"],a["target"])
        kinds=evidence_flags(evidence,(a,b))
        if asymmetric:
            kinds.append("asymmetric_relation")
        # Count unique lexical pairs, separately from directional cases.
        flags.update(kinds)
        categories[a["category"]].update(kinds)
        anomalies.append({"pair":pair,"category":a["category"],"expected":a["expected"],
                          "forward":a,"reverse":b,"flags":sorted(kinds),
                          "failed_directions":len(wrong),"evidence":evidence})
    breadth={}
    for r in report["rows"]:
        breadth[normalize(r["target"])]=r["candidate_count"]
    report.update({"pairs":len(pairs),"anomalous_pairs":len(anomalies),
                   "asymmetric_pairs":sum("asymmetric_relation" in r["flags"] for r in anomalies),
                   "anomalies":anomalies,"flag_counts":dict(flags.most_common()),
                   "flags_by_category":{k:dict(v.most_common()) for k,v in sorted(categories.items())},
                   "ambiguous_pairs":ambiguous,
                   "homonym_triads":homonym_triads(report["rows"]),
                   "candidate_breadth":{"unique_surfaces":len(breadth),
                     "p50":percentile(breadth.values(),.5),"p95":percentile(breadth.values(),.95),
                     "p99":percentile(breadth.values(),.99),
                     "largest":sorted(breadth.items(),key=lambda x:(-x[1],x[0]))[:25]}})
    return report
