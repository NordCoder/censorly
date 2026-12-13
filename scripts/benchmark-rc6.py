"""Benchmark both RC6 architectures on identical frozen workload bytes."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import gc
import hashlib
from importlib.metadata import version
import json
import math
from pathlib import Path
import platform
import resource
import time

from censorly.lexicon.family_rc4 import MaterializedRC4
from censorly.lexicon.wiktionary_evidence import EvidenceStore
from censorly.matching.family import FamilyMatcher
from censorly.matching import MatchTarget
from censorly.morphology.russian import RussianMorphology
from censorly.normalization import normalize
from censorly.lexicon.rc6_dynamic import Profiles, HybridMatcher, StaticIndex, HybridIndex, POLICY
from censorly.lexicon.rc5_neural import confusion
from censorly.disambiguation.embeddings import E5Encoder

RC4="a4e7fbad51ef52dcfcf4cf1687f72483968331775284a0ff10142b37753384f7"
WHEEL_SHA="a134bf1ee0bbfcaa121afdc889de90d3f127efb3da0f44a05e7801521a162857"

def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def peak_rss():
    # Linux CI: ru_maxrss is KiB; process high-water, not incremental RSS.
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024

def clear_caches():
    for obj,name in ((Profiles,"segmentation"),(Profiles,"describe"),(Profiles,"profile"),
                     (Profiles,"target"),(HybridMatcher,"neighbors"),(HybridMatcher,"forms")):
        getattr(obj,name).cache_clear()

def quality_static(rows,lex,morph):
    matcher=FamilyMatcher(lex,morph.known_surface_forms)
    by_target=defaultdict(list)
    for i,r in enumerate(rows):
        by_target[r["target"]].append(i)
    values=[None]*len(rows)
    for target,indices in sorted(by_target.items()):
        answers=matcher.candidates(MatchTarget("ru",target,"","X"))
        for i in indices:
            values[i]=(normalize(rows[i]["guess"]) in answers,"static_lookup")
    return values,{"target_queries":len(by_target)}

def quality_hybrid(rows,lex,morph,store,segmenter,encoder):
    profiles=Profiles(morph,store,segmenter,encoder)
    matcher=HybridMatcher(lex,morph,profiles)
    targets=profiles.prepare([(r["target"],r["context"]) for r in rows])
    # Group guesses to exercise lazy inference once per unique spelling.
    by_guess=defaultdict(list)
    for i,row in enumerate(rows):
        by_guess[row["guess"]].append(i)
    values=[None]*len(rows)
    for guess,indices in sorted(by_guess.items()):
        for i in indices:
            row=rows[i]
            decision=matcher.pair(guess,targets[row["target"],row["context"]])
            values[i]=(decision.accepted,decision.reason)
    return values,{"profile_stats":dict(profiles.stats),"matcher_stats":dict(matcher.stats),
                   "selected_contexts":sum(t.selected is not None and bool(t.context) for t in targets.values())}

def stats(rows,values):
    packs=defaultdict(list)
    for row,(actual,reason) in zip(rows,values,strict=True):
        packs[row["pack"]].append({**row,"actual":actual,"reason":reason})
    results={}
    for pack,items in sorted(packs.items()):
        m=confusion(items,[r["actual"] for r in items])
        m["unique_groups"]=len({r["group"] for r in items})
        m["reasons"]=dict(Counter(r["reason"] for r in items))
        m["cases"]=len(items)
        # Exclude exact repeats and ambiguous expected values from both
        # direction-specific and unordered summaries.
        m["errors"]=sum(r["expected"] is not None and r["actual"]!=r["expected"] for r in items)
        results[pack]=m
    return results

def quantile(values,q):
    return sorted(values)[max(0,math.ceil(q*len(values))-1)]/1e6

def measure(index,queries):
    wall=time.perf_counter()
    cpu=time.process_time()
    ns=[]
    hits=0
    sha=hashlib.sha256()
    for guess in queries:
        start=time.perf_counter_ns()
        out=index.query(guess)
        ns.append(time.perf_counter_ns()-start)
        if tuple(sorted(set(out)))!=out:
            raise ValueError("unsorted or duplicate occurrence IDs")
        if any(not 0<=i<(index.size if isinstance(index,StaticIndex) else len(index.items)) for i in out):
            raise ValueError("revealed outside article")
        hits+=len(out)
        sha.update(json.dumps([guess,out],ensure_ascii=False,separators=(",",":")).encode()+b"\n")
    return dict(queries=len(queries),p50_ms=quantile(ns,.5),p95_ms=quantile(ns,.95),
                p99_ms=quantile(ns,.99),max_ms=max(ns)/1e6,
                seconds=time.perf_counter()-wall,cpu_seconds=time.process_time()-cpu,
                reveals=hits,output_sha256=sha.hexdigest())

def run_load(mode,workloads,lex,morph,store=None,segmenter=None,encoder=None):
    results=[]
    for spec in workloads:
        clear_caches()
        gc.collect()
        items=[(r["word"],r["context"]) for r in spec["occurrences"]]
        wall=time.perf_counter()
        cpu=time.process_time()
        if mode=="static":
            index=StaticIndex(items,FamilyMatcher(lex,morph.known_surface_forms))
        else:
            profiles=Profiles(morph,store,segmenter,encoder)
            matcher=HybridMatcher(lex,morph,profiles)
            index=HybridIndex(items,matcher)
            if matcher.stats["graph_queries"]:
                raise ValueError("hybrid prep expanded static family graph")
        prep={"seconds":time.perf_counter()-wall,"cpu_seconds":time.process_time()-cpu}
        if mode=="hybrid":
            prep["profile_stats"]=dict(profiles.stats)
        size=index.storage()
        cold=measure(index,spec["cold"])
        after_cold=dict(index.stats)
        warm=measure(index,spec["warm"])
        after_warm=dict(index.stats)
        # Index output must be equal to same algorithm's pair decisions.
        # Sample actual occurrences after timed phases; no extra inference
        # contaminates cold/warm measurements.
        checks=0
        for guess in spec["cold"][:6]:
            result=set(index.query(guess))
            if mode=="hybrid":
                for pos in range(0,len(items),max(1,len(items)//32)):
                    expected=matcher.pair(guess,index.targets[items[pos]]).accepted
                    if expected!=(pos in result):
                        raise ValueError("hybrid pair/index parity failed")
                    checks+=1
            else:
                verifier=FamilyMatcher(lex,morph.known_surface_forms)
                for pos in range(0,len(items),max(1,len(items)//32)):
                    expected=normalize(guess) in verifier.candidates(MatchTarget("ru",items[pos][0],"","X"))
                    if expected!=(pos in result):
                        raise ValueError("static pair/index parity failed")
                    checks+=1
        results.append({"id":spec["id"],"profiles":spec["profiles"],"occurrences":len(items),
                        "prep":prep,"index_size":size,"cold":cold,"warm":warm,
                        "stats_after_cold":after_cold,"stats_after_warm":after_warm,
                        "parity_checks":checks,"process_peak_rss_bytes":peak_rss()})
        print("RC6 LOAD",json.dumps(results[-1],ensure_ascii=False),flush=True)
        del index
        if mode=="hybrid":
            del profiles,matcher
        clear_caches()
        gc.collect()
    return results

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=("static","hybrid"),required=True)
    for name in ("workload","workload-sha","rc4-db","output"):
        p.add_argument("--"+name,type=Path,required=True)
    for name in ("evidence","e5-model","wheel"):
        p.add_argument("--"+name,type=Path)
    args=p.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("report must be new")
    workload_sha=digest(args.workload)
    if workload_sha!=args.workload_sha.read_text().split()[0]:
        raise ValueError("workload hash mismatch")
    data=json.loads(args.workload.read_text())
    rows=data["cases"]
    if len(rows)<5000 or len({r["id"] for r in rows})!=len(rows):
        raise ValueError("invalid common corpus")
    report={"scope":"offline pair quality and local CPU synthetic article load; not HTTP",
            "mode":args.mode,"release_gate":False,"workload_sha256":workload_sha,
            "workload_metadata":data["metadata"],"python":platform.python_version(),
            "machine":platform.machine(),"packages":{k:version(k) for k in ("pymorphy3","pymorphy3-dicts-ru")}}
    start=time.perf_counter()
    with ExitStack() as stack:
        lex=stack.enter_context(MaterializedRC4(args.rc4_db))
        if lex.metadata["fingerprint"]!=RC4:
            raise ValueError("RC4 snapshot changed")
        report["rc4_fingerprint"]=RC4
        morph=RussianMorphology()
        store=segmenter=encoder=None
        if args.mode=="hybrid":
            if not all((args.evidence,args.e5_model,args.wheel)) or digest(args.wheel)!=WHEEL_SHA:
                raise ValueError("hybrid assets missing or unverified")
            from slovorez import Slovorez
            if version("slovorez")!="0.2.0":
                raise ValueError("unexpected Slovorez version")
            store=stack.enter_context(EvidenceStore(args.evidence))
            if store.metadata["manifest"]["sha256"]!=lex.metadata["evidence_manifest"]["sha256"]:
                raise ValueError("gloss source differs from RC4 evidence snapshot")
            segmenter=Slovorez.from_pretrained(providers=["CPUExecutionProvider"])
            encoder=E5Encoder(args.e5_model,max_length=96,batch_size=32)
            report["policy"]=POLICY
            report["models"]={"slovorez":version("slovorez"),"wheel_sha256":WHEEL_SHA,
                              "e5_fingerprint":encoder.fingerprint,
                              "e5_files":{name:digest(args.e5_model/name) for name in ("model.onnx","tokenizer.json")}}
        report["initialization_seconds"]=time.perf_counter()-start
        # Performance first: quality does not warm model/lexical caches for
        # timed requests. Model loading is measured separately.
        report["load"]=run_load(args.mode,data["workloads"],lex,morph,store,segmenter,encoder)
        wall=time.perf_counter()
        if args.mode=="static":
            values,info=quality_static(rows,lex,morph)
        else:
            values,info=quality_hybrid(rows,lex,morph,store,segmenter,encoder)
        report["quality_seconds"]=time.perf_counter()-wall
        report["quality_info"]=info
        report["quality"]=stats(rows,values)
        report["predictions"]=[{"id":r["id"],"actual":v,"reason":why}
                               for r,(v,why) in zip(rows,values,strict=True)]
        report["peak_rss_bytes"]=peak_rss()
    report["total_seconds"]=time.perf_counter()-start
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    print("RC6 SUMMARY",json.dumps({k:v for k,v in report.items() if k!="predictions"},
                                  ensure_ascii=False,allow_nan=False),flush=True)

if __name__=="__main__":
    main()
