"""RC4.4 conservative branch-conflict research on materialized RC3 families.

A Wiktionary record is not a guaranteed sense. Explicit assignments to
distinct records are observations, not proof from missing links. Never
merge by spelling, train on corpus labels, or alter the active matcher.
"""
from collections import Counter, defaultdict
from functools import lru_cache
import unicodedata

from ..normalization import normalize
from ..matching import MatchTarget
from ..compilation.acceptance import metrics
from .family_stress import Witnesses, homonym_triads
from .wiktionary_evidence import lookup, single_word
import json

POS_MAP={"NOUN":"noun","VERB":"verb","ADJ":"adj","ADV":"adv","NUM":"num"}
POLICIES=("branch_cut","branch_cut_with_direct_rescue")


def spelling(word):
    # Keep ё distinct. Strip stress only for lexical record alignment.
    return unicodedata.normalize("NFC",word.replace("\u0301","")).lower()


class BranchEvidence:
    def __init__(self,store):
        self.store=store

    @lru_cache(maxsize=16384)
    def records(self,lemma,pos):
        wiki_pos=POS_MAP.get(pos)
        if wiki_pos is None:
            return ()
        result=[]
        for row in self.store.db.execute(
            "SELECT id,word,data FROM entries WHERE lookup=? AND pos=? ORDER BY id",
            (lookup(lemma),wiki_pos)
        ):
            if spelling(row["word"])!=spelling(lemma):
                continue
            data=json.loads(row["data"])
            senses=data.get("senses",[])
            # Form-only pages are not independent homonym records.
            if any(s.get("form_of") for s in senses):
                continue
            links=defaultdict(list)
            for link in self.store.links(row["id"]):
                if link["kind"]=="related" and single_word(link["word"]):
                    links[spelling(link["word"])].append(link["ordinal"])
            result.append((row["id"],dict(links)))
        return tuple(result)

    def partition(self,pivot,left,right):
        """Two positively assigned, disjoint sets of headword records.

        An unassigned endpoint, shared record, or identical endpoint
        spelling means no branch conflict can be established here.
        """
        a,b=spelling(left["lemma"]),spelling(right["lemma"])
        if a==b or spelling(pivot["lemma"]) in {a,b}:
            return None
        rows=self.records(pivot["lemma"],pivot["pos"])
        if len(rows)<2:
            return None
        l={i:links[a] for i,links in rows if a in links}
        r={i:links[b] for i,links in rows if b in links}
        if not l or not r or l.keys()&r.keys():
            return None
        return {"pivot":pivot,"left":left,"right":right,
                "left_records":l,"right_records":r}

    def direct_support(self,left,right):
        # A related link may itself be broad/noisy, but any explicit
        # counterevidence is grounds to preserve a pair in the safer policy.
        result=[]
        for a,b in ((left,right),(right,left)):
            for ident,links in self.records(a["lemma"],a["pos"]):
                if spelling(b["lemma"]) in links:
                    result.append({"entry_id":ident,"from":a["lemma"],"to":b["lemma"],
                                   "ordinals":links[spelling(b["lemma"])]})
        return result


class BranchAudit:
    def __init__(self,lexicon,evidence):
        self.native=Witnesses(lexicon)
        self.evidence=evidence

    @lru_cache(maxsize=2048)
    def members(self,ident):
        return frozenset(r[0] for r in self.native.db.execute(
            "SELECT node_id FROM family_members WHERE family_id=?",(ident,)))

    def endpoint_cut(self,a,b,members):
        nodes=self.native.nodes
        if a==b:
            return {"status":"same_native_node"}
        native=self.native.path((a,),(b,),members)
        if native["status"]!="found":
            # Pair overlays may have no path inside their own member set.
            # Do not turn a missing witness into evidence for rejection.
            return {"status":"no_internal_path","path_status":native["status"]}
        # Every cut vertex lies on any path between endpoints. Test only
        # internal vertices of a real witness, not unrelated family nodes.
        pivots=[edge["to"]["id"] for edge in native["edges"][:-1]]
        for pivot in pivots:
            proof=self.evidence.partition(nodes[pivot],nodes[a],nodes[b])
            if proof is None:
                continue
            after=self.native.path((a,),(b,),members-{pivot})
            if after["status"]!="disconnected":
                continue
            return {"status":"cut","partition":proof,"native_path":native,
                    "direct_support":self.evidence.direct_support(nodes[a],nodes[b])}
        return {"status":"unresolved"}

    def assess(self,guess,target):
        # Inspect every actual shared family and every compatible endpoint
        # pair. A single unresolved alternative prevents a global veto.
        a={r["id"] for r in self.native.endpoints(guess)}
        b={r["id"] for r in self.native.endpoints(target)}
        families=[]
        tested=0
        for row in self.native.db.execute("""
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
            members=self.members(row["id"])
            left,right=sorted(a&members),sorted(b&members)
            pairs=[]
            for x in left:
                for y in right:
                    tested+=1
                    if tested>50_000:
                        raise ValueError("branch witness budget exceeded")
                    pairs.append({"left_id":x,"right_id":y,**self.endpoint_cut(x,y,members)})
            families.append({**dict(row),"pairs":pairs,
                "all_cut":bool(pairs) and all(p["status"]=="cut" for p in pairs),
                "has_direct_support":any(p.get("direct_support") for p in pairs)})
        blocked=bool(families) and all(f["all_cut"] for f in families)
        rescued=any(f["has_direct_support"] for f in families)
        return {"families":families,"endpoint_pairs":tested,
                "branch_cut":blocked,"branch_cut_with_direct_rescue":blocked and not rescued}


def compare_branches(matcher,lexicon,store,known_forms,datasets):
    audit=BranchAudit(lexicon,BranchEvidence(store))
    projections={mode:defaultdict(list) for mode in ("baseline",*POLICIES)}
    reports={}
    for dataset,cases in datasets.items():
        seen={}
        for case in cases:
            if case.get("language","ru")!="ru":
                continue
            a,b=case["guess"],case["target"]
            actual=matcher.match(a,MatchTarget("ru",b,"","X")) is not None
            row={**case,"baseline":actual,"actual":actual}
            projections["baseline"][dataset].append(row)
            exact_or_inflection=normalize(a)==normalize(b) or normalize(a) in {
                normalize(s) for s in known_forms(b)}
            proof=None
            if actual and not exact_or_inflection:
                key=tuple(sorted((normalize(a),normalize(b))))
                if key not in seen:
                    seen[key]=audit.assess(*key)
                proof=seen[key]
            for mode in POLICIES:
                veto=bool(proof and proof[mode])
                result={**row,"actual":actual and not veto}
                if veto:
                    result["proof"]=proof
                projections[mode][dataset].append(result)
        reports[dataset]={"distinct_accepted_pairs_examined":len(seen),
                          "pairs_with_cut":sum(p["branch_cut"] for p in seen.values()),
                          "pairs_with_rescued_cut":sum(p["branch_cut"] and not p["branch_cut_with_direct_rescue"] for p in seen.values())}
    result={}
    for mode,datasets_rows in projections.items():
        stats={}
        for name,rows in datasets_rows.items():
            changes=[r for r in rows if r["baseline"]!=r["actual"]]
            stats[name]={"matcher":metrics(rows),"removed_false_positive":sum(r["expected"] is False for r in changes),
                         "lost_positive":sum(r["expected"] is True for r in changes),
                         "optional_changes":sum(r["expected"] is None for r in changes),
                         "changes":changes}
        stress=datasets_rows.get("family-stress-v1.json",[])
        directions={(r["guess"],r["target"]):r["actual"] for r in stress}
        result[mode]={"datasets":stats,"homonym_triads":homonym_triads(stress),
                      "stress_asymmetric_pairs":sum(v!=directions.get((b,a),v)
                              for (a,b),v in directions.items())//2}
    return {"scope":"shadow_pair_veto","policies":result,"coverage":reports}
