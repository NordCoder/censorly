"""Materialize and measure the combined research RC4 snapshot."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import time

from censorly.lexicon.family_rc4 import materialize, MaterializedRC4
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_stress import homonym_triads, percentile, validate_corpus
from censorly.matching import MatchTarget
from censorly.matching.family import FamilyMatcher
from censorly.morphology.russian import RussianMorphology
from censorly.normalization import normalize
from censorly.compilation.acceptance import metrics
from censorly.compilation.publication import artifact_bytes, write_exclusive

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
DATASETS=("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
          "native-derivation-holdout-v4.json","family-stress-v1.json","family-rc4-holdout-v1.json")


def evaluate(baseline,candidate,known_forms,datasets):
    old=FamilyMatcher(baseline,known_forms)
    new=FamilyMatcher(candidate,known_forms)
    grouped=defaultdict(list)
    for name,cases in datasets.items():
        for case in cases:
            if case.get("language","ru")=="ru":
                grouped[case["target"]].append((name,case))
    rows=defaultdict(list)
    breadth={}
    for target,items in sorted(grouped.items()):
        mt=MatchTarget("ru",target,"","X")
        a,b=set(old.candidates(mt)),set(new.candidates(mt))
        family=set(candidate.family_surfaces(target))
        independent={normalize(target)}|{normalize(s) for s in known_forms(target)}
        independent.discard("")
        if b!=family|independent:
            raise ValueError("candidate lookup and matcher disagree")
        breadth[target]={"before":len(a),"after":len(b),"added":len(b-a),"removed":len(a-b)}
        for name,case in items:
            key=normalize(case["guess"])
            rows[name].append({**case,"baseline":key in a,"actual":key in b,
                               "family_only":key in family or key==normalize(target)})
    results={}
    for name,items in sorted(rows.items()):
        changes=[r for r in items if r["baseline"]!=r["actual"]]
        groups=defaultdict(list)
        for r in items:
            groups[r.get("category","required")].append(r)
        results[name]={"baseline":metrics(items,"baseline"),"matcher":metrics(items),
                       "family_only":metrics(items,"family_only"),
                       "categories":{k:metrics(v) for k,v in sorted(groups.items())},
                       "recovered_positive":sum(r["expected"] is True and r["actual"] for r in changes),
                       "lost_positive":sum(r["expected"] is True and not r["actual"] for r in changes),
                       "new_false_positive":sum(r["expected"] is False and r["actual"] for r in changes),
                       "removed_false_positive":sum(r["expected"] is False and not r["actual"] for r in changes),
                       "changes":changes}
    stress=rows.get("family-stress-v1.json",[])
    dirs={(r["guess"],r["target"]):r["actual"] for r in stress}
    mandatory=[results[n]["matcher"] for n in ("family-v4.json","family-v4-boundary.json") if n in results]
    gate=len(mandatory)==2 and all(m["positives"]==m["positive_hits"] and not m["false_positives"] for m in mandatory)
    return {"scope":"actual_materialized_research_matcher","datasets":results,
            "mandatory_cases_passed":gate,"homonym_triads":homonym_triads(stress),
            "stress_asymmetric_pairs":sum(v!=dirs.get((b,a),v) for (a,b),v in dirs.items())//2,
            "breadth":{key:{"p50":percentile([v[key] for v in breadth.values()],.5),
                            "p95":percentile([v[key] for v in breadth.values()],.95),
                            "p99":percentile([v[key] for v in breadth.values()],.99),
                            "max":max((v[key] for v in breadth.values()),default=0),
                            "total":sum(v[key] for v in breadth.values())}
                       for key in ("before","after","added","removed")}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("baseline","evidence","native","db","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    paths=[args.baseline,args.evidence,args.native,args.db,args.output]
    if len({p.resolve() for p in paths})!=5 or args.output.exists() or args.output.is_symlink():
        parser.error("inputs, candidate DB and new report must be distinct")
    data={}
    hashes={}
    for name in DATASETS:
        raw=(QUALITY/name).read_bytes()
        data[name]=json.loads(raw)
        hashes[name]=hashlib.sha256(raw).hexdigest()
    validate_corpus(data["family-rc4-holdout-v1.json"])
    start=time.perf_counter()
    build=materialize(args.baseline,args.evidence,args.native,args.db)
    print("RC4 BUILD",json.dumps(build,ensure_ascii=False),flush=True)
    with FamilyLexicon(args.baseline) as old, MaterializedRC4(args.db) as new:
        morph=RussianMorphology()
        report=evaluate(old,new,morph.known_surface_forms,data)
        report["build"]=build
    holdout=report["datasets"]["family-rc4-holdout-v1.json"]
    hm=holdout["matcher"]
    report["holdout_thresholds_passed"]=(hm["positive_hits"]*10>=hm["positives"]*9 and
        hm["false_positives"]*20<=hm["negatives"])
    report["release_gate_passed"]=False
    report["corpus_sha256"]=hashes
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("RC4 SUMMARY",json.dumps({**report,"datasets":{
        k:{a:b for a,b in v.items() if a not in {"changes","categories"}}
        for k,v in report["datasets"].items()}},ensure_ascii=False),flush=True)
    for name,result in report["datasets"].items():
        for row in result["changes"]:
            print("RC4 CHANGE",name,json.dumps(row,ensure_ascii=False),flush=True)
    # Research only: failed quality gates are reported, not bypassed for
    # production. The RC3 production reader rejects this database type.
    return 0


if __name__=="__main__":
    raise SystemExit(main())
