"""Compare ready dictionary sources on fixed directional pair corpora."""
import argparse
from collections import defaultdict
from contextlib import ExitStack
from hashlib import sha256
from importlib.metadata import version
import json
from pathlib import Path
import time

from censorly.lexicon.rc5_sources import SourceGraph, policies
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_rc4 import MaterializedRC4
from censorly.matching.family import FamilyMatcher
from censorly.matching import MatchTarget
from censorly.morphology.russian import RussianMorphology, compatible
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
OLD=("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
     "native-derivation-holdout-v4.json","family-stress-v1.json","family-rc4-holdout-v1.json")
PIN={"derinet":"5c769d95a2e49caa7f50f75fdacb1db1f1d2a23aa06a9d3de0364b03ca92ac55",
     "derivbase":"960c5f5ca0af8410223722ec9a34007d59c7ab3caf34c2cfbdbc3efadbbb7bed",
     "morphynet":"ad3c778df01ee168cb5fbebc25ef9d02195ce2337feb29e8b70405af4a6419a0"}

def digest(path):
    with path.open("rb") as stream:
        return __import__("hashlib").file_digest(stream,"sha256").hexdigest()

def metrics(rows,policy):
    tp=fp=tn=fn=optional=optional_hits=0
    for row in rows:
        y=row["expected"]
        pred=row["predictions"][policy]
        if y is None:
            optional+=1
            optional_hits+=pred
        elif y:
            tp+=pred
            fn+=not pred
        else:
            fp+=pred
            tn+=not pred
    ratio=lambda a,b:a/b if b else None
    return dict(tp=tp,fp=fp,tn=tn,fn=fn,optional=optional,optional_hits=optional_hits,
                precision=ratio(tp,tp+fp),recall=ratio(tp,tp+fn),
                specificity=ratio(tn,tn+fp),f1=ratio(2*tp,2*tp+fp+fn))

def load_cases():
    data={}
    hashes={}
    for name in (*OLD,"rc5-wave1-v1.json"):
        path=QUALITY/name
        hashes[name]=digest(path)
        data[name]=[row for row in json.loads(path.read_text(encoding="utf-8"))
                    if row.get("language","ru")=="ru"]
    fresh=data["rc5-wave1-v1.json"]
    for split in ("dev","test"):
        data["rc5-wave1-v1.json:"+split]=[r for r in fresh if r["split"]==split]
    return data,hashes

def evaluate(graphs,morph,base,new,data):
    endpoint_cache={}
    known_cache={}
    rc3_cache={}
    rc4_cache={}
    pair_cache={}
    def lookup(word):
        if word not in endpoint_cache:
            analyses={(p.normal_form,pos) for spelling in {word.lower(),normalize(word)}
                      for p in morph.analyzer.parse(spelling) if p.is_known
                      for pos in ("NOUN","VERB","ADJ","ADV","NUM") if compatible(p,pos)}
            endpoint_cache[word]=[g.endpoints(word,analyses) for g in graphs]
        return endpoint_cache[word]
    def get_candidates(matcher,cache,word):
        if word not in cache:
            cache[word]=set(matcher.candidates(MatchTarget("ru",word,"","X")))
        return cache[word]
    result={}
    for name,cases in data.items():
        rows=[]
        for case in cases:
            guess,target=case["guess"],case["target"]
            a,b=lookup(guess),lookup(target)
            if (guess,target) not in pair_cache:
                pair_cache[guess,target]=[g.evidence(x,y) for g,x,y in zip(graphs,a,b)]
            d,db,m=pair_cache[guess,target]
            if target not in known_cache:
                known_cache[target]={normalize(target),*map(normalize,morph.known_surface_forms(target))}
            key=normalize(guess)
            known=key in known_cache[target]
            rc3=key in get_candidates(base,rc3_cache,target)
            rc4=key in get_candidates(new,rc4_cache,target) if new is not None else None
            rows.append({**case,"evidence":{"derinet":d,"derivbase":db,"morphynet":m},
                         "predictions":policies(d,db,m,known,rc3,rc4)})
        result[name]=rows
    return result

def summarize(rows):
    if not rows:
        raise ValueError("empty evaluation")
    modes=tuple(rows[0]["predictions"])
    groups=defaultdict(list)
    for row in rows:
        groups[row.get("category","mandatory")].append(row)
    report={}
    for p in modes:
        stats=metrics(rows,p)
        changed=[row for row in rows if row["predictions"][p]!=row["predictions"]["rc3"]]
        directions={(row["guess"],row["target"]):row["predictions"][p] for row in rows}
        stats.update({
            "categories":{g:metrics(v,p) for g,v in sorted(groups.items())},
            "changes_vs_rc3":len(changed),
            "recovered_positive":sum(row["expected"] is True and row["predictions"][p] for row in changed),
            "lost_positive":sum(row["expected"] is True and not row["predictions"][p] for row in changed),
            "new_false_positive":sum(row["expected"] is False and row["predictions"][p] for row in changed),
            "removed_false_positive":sum(row["expected"] is False and not row["predictions"][p] for row in changed),
            "asymmetric_pairs":sum(v!=directions.get((b,a),v) for (a,b),v in directions.items())//2,
        })
        report[p]=stats
    return {"policies":report,"coverage":{g:sum(row["evidence"][g]["covered"] for row in rows)
                                          for g in ("derinet","derivbase","morphynet")}}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("derinet","derivbase","morphynet","rc3-db","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--rc4-db",type=Path)
    args=parser.parse_args()
    start=time.perf_counter()
    actual={key:digest(getattr(args,key)) for key in PIN}
    if actual!=PIN:
        raise ValueError("source hash mismatch")
    graphs=[SourceGraph.uder(args.derinet),SourceGraph.uder(args.derivbase),
            SourceGraph.morphynet(args.morphynet)]
    if graphs[0].stats["nodes"]!=337632 or graphs[0].stats["edges"]!=164725:
        raise ValueError("DeriNet source count mismatch: "+str(graphs[0].stats))
    data,hashes=load_cases()
    with ExitStack() as stack:
        lex=stack.enter_context(FamilyLexicon(args.rc3_db))
        morph=RussianMorphology()
        old=FamilyMatcher(lex,morph.known_surface_forms)
        new=None
        if args.rc4_db:
            new=FamilyMatcher(stack.enter_context(MaterializedRC4(args.rc4_db)),morph.known_surface_forms)
        rows=evaluate(graphs,morph,old,new,data)
        report={"scope":"offline pair projection; RC3/RC4 actual matcher; no production promotion",
                "hashes":actual,"corpora":hashes,"rc3_fingerprint":lex.metadata["fingerprint"],
                "rc4_fingerprint":new.lexicon.metadata["fingerprint"] if new else None,
                "versions":{k:version(k) for k in ("pymorphy3","pymorphy3-dicts-ru")},
                "graphs":dict(zip(PIN,[g.stats for g in graphs])),
                "datasets":{name:summarize(items) for name,items in rows.items()},
                "rows":rows,"release_gate":False,"seconds":time.perf_counter()-start}
    # Avoid distributing raw source-native IDs or witnesses from the licensed
    # dictionary; keep per-case flags/predictions and aggregate metrics.
    for items in report["rows"].values():
        for row in items:
            for evidence in row["evidence"].values():
                evidence.pop("witnesses",None)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2)
    old_surfaces={normalize(row[k]) for name in OLD for row in data[name] for k in ("guess","target")}
    fresh_surfaces={normalize(row[k]) for row in data["rc5-wave1-v1.json"] for k in ("guess","target")}
    # Overlap with earlier diagnostics is reported; nothing is silently removed.
    # Within-wave disjoint surface groups are tested separately.
    summary={k:v for k,v in report.items() if k not in ("rows","datasets")}
    summary["overlap_with_old_surfaces"]=len(old_surfaces & fresh_surfaces)
    summary["datasets"]={name:{p:{k:v for k,v in stat.items() if k!="categories"}
                               for p,stat in v["policies"].items()}
                         for name,v in report["datasets"].items()}
    print("RC5 SUMMARY",json.dumps(summary,ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
