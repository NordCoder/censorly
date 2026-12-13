"""Offline diagnostic of native graph topology, not a production match policy.

For authored or held-out labelled cases, measure direct evidence, directed
chains and shared-base paths independently. Preserve original node IDs and
affix/rule metadata. Never infer a relation from spelling or join sources.
"""
from dataclasses import asdict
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
        self.engine = DerivationalMatcher(graph, lambda lang, lemma, pos: adapter.forms(lemma, pos), max_depth=2)
        self.direct_engine = DerivationalMatcher(graph, lambda lang, lemma, pos: adapter.forms(lemma, pos), max_depth=1)

    @lru_cache(maxsize=32768)
    def forms(self, lemma, pos):
        return frozenset({lemma, *(normalize(v) for v in self.adapter.forms(lemma,pos))})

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
                paths=self.engine.native_paths(source,start,4,allow_shared_base=True,max_states=10000)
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
            # The real v3.1 matcher additionally has typed aspect bridges
            # and cross-source ambiguity guards; topology alone cannot
            # reconstruct its policy. Use actual results as the baseline.
            truncated=any(r["truncated"] for rs in evidence.values() for r in rs)
            actual_direct=bool(audit.direct_engine.match(case["guess"],target))
            actual_chain=bool(current)
            predictions["direct"]=actual_direct
            predictions["direct_or_uder_chain_2"]=actual_chain
            for depth in (2,3,4):
                name=f"direct_or_uder_family_{depth}"
                # Only add UDer-native paths supported by every original
                # start identity. Do not resurrect rejected MorphyNet edges.
                shared=supports(evidence.get(UDER,[]),lambda p:len(p)<=depth)
                predictions[name]=actual_direct or shared
            rows.append(dict(case,lemma=token.lemma,pos=token.pos,inflection=inflection,
                             truncated=truncated,predictions=predictions,evidence=evidence,
                             production_evidence=asdict(current) if current else None))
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
        if row["category"]=="memory_family" or row["expected"]!=row["predictions"]["direct_or_uder_chain_2"]:
            # Compact explanation in CI, full paths in JSON artifact.
            print("GRAPH CASE",json.dumps({k:row[k] for k in ("id","target","guess","expected","predictions","evidence","production_evidence")},ensure_ascii=False))


if __name__=="__main__":
    main()
