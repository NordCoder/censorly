"""Offline diagnostic of native graph topology, not a production match policy.

For authored or held-out labelled cases, measure direct evidence, directed
chains and shared-base paths independently. Preserve original node IDs and
affix/rule metadata. Never infer a relation from spelling or join sources.
"""
from collections import deque
from functools import lru_cache
import argparse
import json
from pathlib import Path

from censorly.lexicon import Lexicon
from censorly.lexicon.wordformation import UDER, morph_source
from censorly.matching import MatchTarget
from censorly.matching.derivational import DerivationalMatcher
from censorly.morphology import analyze_document, load_pipeline
from censorly.morphology.russian import RussianMorphology
from censorly.morphology.english import EnglishMorphology
from censorly.normalization import normalize
from censorly.quality.metrics import matching_metrics


class NativeAudit:
    def __init__(self, graph, adapter, language):
        self.graph = graph
        self.adapter = adapter
        self.language = language
        self.sources = ([UDER] if language == "ru" else []) + [morph_source(language)]
        self.engine = DerivationalMatcher(graph, lambda lang, lemma, pos: adapter.forms(lemma, pos))
        self.direct_engine = DerivationalMatcher(graph, lambda lang, lemma, pos: adapter.forms(lemma, pos), max_depth=1)

    @lru_cache(maxsize=16384)
    def neighbors(self, source, node, direction):
        a,b = ("parent_id","child_id") if direction=="down" else ("child_id","parent_id")
        return tuple(tuple(r) for r in self.graph.db.execute(f"""
            SELECT n.node_id,n.normalized,n.pos,e.raw_kind
            FROM derivation_edges e JOIN derivation_nodes n
              ON n.source_id=e.source_id AND n.node_id=e.{b}
            WHERE e.source_id=? AND e.{a}=? ORDER BY n.node_id,e.raw_kind
        """, (source,node)))

    @lru_cache(maxsize=32768)
    def forms(self, lemma, pos):
        return frozenset({lemma, *(normalize(v) for v in self.adapter.forms(lemma,pos))})

    def paths(self, source, start, depth, max_states=10000):
        """One shortest witness per endpoint and direction pattern.

        Only direct, monotone chains, or up-then-down (shared base).
        Down-then-up through a shared derivative is not a family witness.
        Keep separate witnesses for different patterns; no cross-source links.
        Abort rather than use a partially explored graph on budget exhaustion.
        """
        found={}
        queue=deque([(start, (), frozenset({start}))])
        expanded=0
        while queue:
            node,path,seen=queue.popleft()
            if len(path)==depth:
                continue
            directions=("down",) if path and path[-1]["direction"]=="down" else ("up","down")
            for direction in directions:
                for other,lemma,pos,raw in self.neighbors(source,node,direction):
                    if other in seen:
                        continue
                    expanded+=1
                    if expanded>max_states:
                        return None
                    steps=path+({"from":node,"to":other,"lemma":lemma,"pos":pos,
                                 "direction":direction,"relation":raw},)
                    pattern=tuple(s["direction"] for s in steps)
                    key=(lemma,pos,pattern)
                    if key not in found:
                        found[key]=steps
                    queue.append((other,steps,seen|{other}))
        return found

    def inspect(self, token, guess):
        output={}
        key=normalize(guess)
        for source in self.sources:
            if source not in self.engine.source_ids:
                continue
            starts=self.engine._nodes(source,normalize(token.lemma),token.pos)
            records=[]
            for start in starts:
                # The wider MorphyNet walk is diagnostic ONLY: its IDs do not
                # distinguish homonyms and are unsafe for production chaining.
                paths=self.paths(source,start,4)
                if paths is None:
                    records.append({"start":start,"truncated":True,"paths":[]})
                    continue
                matches=[list(path) for (lemma,pos,_),path in paths.items() if key in self.forms(lemma,pos)]
                matches.sort(key=lambda p:(len(p),tuple(s["direction"] for s in p),p[-1]["to"]))
                records.append({"start":start,"truncated":False,"paths":matches})
            output[source]=records
        return output


def supports(records, predicate):
    if not records or any(r["truncated"] for r in records):
        return False
    # Require the same endpoint lemma/POS for every matching native identity.
    groups=[{(p[-1]["lemma"],p[-1]["pos"]) for p in r["paths"] if predicate(p)}
            for r in records]
    return bool(set(groups[0]).intersection(*(set(g) for g in groups[1:])))


def features(evidence):
    direct={s for s,records in evidence.items() if supports(records,lambda p:len(p)==1)}
    def monotone(p):
        return len({s["direction"] for s in p})==1
    def uder_support(depth, allow_shared_base):
        return supports(evidence.get(UDER,[]),
                        lambda p:len(p)<=depth and (allow_shared_base or monotone(p)))
    return {
        "direct":bool(direct),
        "direct_consensus":len(direct)>=2,
        "direct_or_uder_chain_2":bool(direct) or uder_support(2,False),
        "direct_or_uder_family_2":bool(direct) or uder_support(2,True),
        "direct_or_uder_family_3":bool(direct) or uder_support(3,True),
        "direct_or_uder_family_4":bool(direct) or uder_support(4,True),
    }


def run(db, dataset, language):
    adapter=RussianMorphology() if language=="ru" else EnglishMorphology()
    nlp=load_pipeline(language)
    rows=[]
    with Lexicon(db) as graph:
        audit=NativeAudit(graph,adapter,language)
        audit.engine.require_language(language)
        for case in json.loads(dataset.read_text(encoding="utf-8")):
            if case["language"]!=language:
                continue
            token=next(t for t in analyze_document(case["text"],language,nlp=nlp).tokens
                       if t.text==case["target"])
            target=MatchTarget(language,token.text,token.lemma,token.pos,token.forms)
            key=normalize(case["guess"])
            inflection=key in {normalize(target.text),normalize(target.lemma),
                               *(normalize(v) for v in target.forms)}
            evidence=audit.inspect(token,case["guess"])
            predictions={k:inflection or v for k,v in features(evidence).items()}
            current=audit.engine.match(case["guess"],target)
            # Always measure the actual production code for the two baseline
            # policies. Record discrepancies in the diagnostic path search
            # rather than silently counting them as production matches.
            truncated=any(r["truncated"] for rs in evidence.values() for r in rs)
            actual_direct=bool(audit.direct_engine.match(case["guess"],target))
            actual_chain=bool(current)
            discrepancy=not truncated and (predictions["direct"]!=actual_direct or
                            predictions["direct_or_uder_chain_2"]!=actual_chain)
            if discrepancy:
                print("GRAPH DISAGREEMENT",json.dumps({"id":case["id"],"target":case["target"],
                    "guess":case["guess"],"predictions":predictions,"actual_direct":actual_direct,
                    "actual_chain":actual_chain,"evidence":evidence},ensure_ascii=False))
            predictions["direct"]=actual_direct
            predictions["direct_or_uder_chain_2"]=actual_chain
            rows.append(dict(case,lemma=token.lemma,pos=token.pos,inflection=inflection,
                             truncated=truncated,discrepancy=discrepancy,predictions=predictions,evidence=evidence))
    if not rows:
        raise ValueError("empty diagnostic dataset")
    metrics={name:matching_metrics([dict(r,actual=r["predictions"][name]) for r in rows])
             for name in rows[0]["predictions"]}
    return {"language":language,"metrics":metrics,"cases":rows}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--lang",choices=("ru","en"),required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve() in {args.db.resolve(),args.data.resolve()}:
        raise ValueError("output must be separate")
    report=run(args.db,args.data,args.lang)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("GRAPH AUDIT",json.dumps(report["metrics"],ensure_ascii=False))
    for row in report["cases"]:
        if row["expected"]!=row["predictions"]["direct_or_uder_chain_2"]:
            # Compact explanation in CI, full paths in JSON artifact.
            print("GRAPH CASE",json.dumps({k:row[k] for k in ("id","target","guess","expected","predictions","evidence")},ensure_ascii=False))


if __name__=="__main__":
    main()
