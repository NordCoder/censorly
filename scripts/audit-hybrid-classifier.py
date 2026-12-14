"""Grouped cross-validation and frozen challenge for RC6.2; no deployment."""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from hashlib import file_digest
from importlib.metadata import version
import json
from pathlib import Path
import statistics
import time

from censorly.lexicon.family_rc4 import MaterializedRC4
from censorly.lexicon.wiktionary_evidence import EvidenceStore
from censorly.lexicon.rc5_sources import SourceGraph
from censorly.lexicon.rc6_dynamic import Profiles, HybridMatcher
from censorly.lexicon.rc62_classifier import (
    SourceEvidence, extract, identities, group_folds, trainable, training_weights,
    decide, calibrate, FEATURE_SETS,
)
from censorly.lexicon.rc5_neural import confusion
from censorly.morphology.russian import RussianMorphology
from censorly.disambiguation.embeddings import E5Encoder
from censorly.normalization import normalize
from censorly.matching import MatchTarget
from censorly.matching.family import FamilyMatcher

ROOT=Path(__file__).resolve().parents[1]
PIN={"workload":"f3b550f404ee92a455670951976ec547679b568300f7ab96ea226bdc6a818a35",
     "derinet":"5c769d95a2e49caa7f50f75fdacb1db1f1d2a23aa06a9d3de0364b03ca92ac55",
     "derivbase":"960c5f5ca0af8410223722ec9a34007d59c7ab3caf34c2cfbdbc3efadbbb7bed",
     "morphynet":"ad3c778df01ee168cb5fbebc25ef9d02195ce2337feb29e8b70405af4a6419a0",
     "wheel":"a134bf1ee0bbfcaa121afdc889de90d3f127efb3da0f44a05e7801521a162857"}
RC4="a4e7fbad51ef52dcfcf4cf1687f72483968331775284a0ff10142b37753384f7"

def digest(path):
    with path.open("rb") as f:
        return file_digest(f,"sha256").hexdigest()

def current_static(rows,lex,morph):
    """Recompute the actual static control, on the very same dictionary epoch."""
    matcher=FamilyMatcher(lex,morph.known_surface_forms)
    by_target=defaultdict(list)
    for row in rows:
        by_target[row["target"]].append(row)
    mismatches=0
    for target,items in sorted(by_target.items()):
        answers=matcher.candidates(MatchTarget("ru",target,"","X"))
        for row in items:
            actual=normalize(row["guess"]) in answers
            row["static"]=actual
            if row["protected"] and not actual:
                raise ValueError("static lost protected form: "+row["id"])
            mismatches+=actual!=bool(row["graph"] or row["protected"])
            # Actual static membership is an admissible candidate in addition
            # to the guess-side graph, even if a source projection is asymmetric.
            row["candidate"]=bool(row["candidate"] or actual)
    return mismatches

def compare_history(rows,static,hybrid,current_fingerprint):
    """Never use historical predictions as the new epoch's control."""
    if any(v["workload_sha256"]!=PIN["workload"] or v["rc4_fingerprint"]!=RC4 for v in (static,hybrid)):
        raise ValueError("historical comparison source differs")
    if len(static["predictions"])!=len(rows) or len(hybrid["predictions"])!=len(rows):
        raise ValueError("historical report length mismatch")
    exact=current_fingerprint==RC4
    drift=defaultdict(Counter)
    historic=defaultdict(list)
    for row,a,b in zip(rows,static["predictions"],hybrid["predictions"],strict=True):
        if row["id"]!=a["id"] or row["id"]!=b["id"]:
            raise ValueError("historical report case mismatch")
        if exact and (row["static"]!=a["actual"] or row["v1"]!=b["actual"]):
            raise ValueError("same-fingerprint reproduction mismatch: "+row["id"])
        for name,old,new in (("static",a["actual"],row["static"]),("hybrid_v1",b["actual"],row["v1"])):
            if old!=new:
                drift[row["pack"]][name+"_changed"]+=1
        historic[row["pack"]].append((row,a["actual"],b["actual"]))
    return {"historical_fingerprint":RC4,"current_fingerprint":current_fingerprint,
            "exact_reproduction":exact,"drift_by_pack":{k:dict(v) for k,v in drift.items()},
            "historical_metrics":{k:{"static":confusion([r[0] for r in v],[r[1] for r in v]),
                                     "hybrid_v1":confusion([r[0] for r in v],[r[2] for r in v])}
                                  for k,v in historic.items()}}

def add_controls(rows):
    for r in rows:
        r["predictions"]={"static":r["static"],"hybrid_v1":r["v1"],
                          "candidate_oracle":r["candidate"],"known_only":r["protected"]}

def fit_experiments(rows,fresh,folds):
    from catboost import CatBoostClassifier
    import numpy as np
    summary={}
    for name,prefixes in FEATURE_SETS.items():
        started=time.perf_counter()
        keys=sorted(k for k in rows[0]["features"] if k.startswith(prefixes))
        def array(items):
            return np.array([[r["features"][k] for k in keys] for r in items],dtype=np.float32)
        matrix=array(rows)
        fresh_matrix=array(fresh)
        fold_reports=[]
        fresh_scores=[]
        thresholds={"full":[],"additive":[]}
        for f in range(5):
            cal=(f+1)%5
            train=[i for i,r in enumerate(rows) if folds[i] not in (f,cal) and trainable(r)]
            calib=[i for i,r in enumerate(rows) if folds[i]==cal and
                   r["pack"] in ("authored","paradigm_expansion") and r["expected"] is not None]
            test=[i for i,r in enumerate(rows) if folds[i]==f]
            tr=[rows[i] for i in train]
            y=[int(r["expected"]) for r in tr]
            if len(set(y))!=2:
                raise ValueError("fold lacks class coverage")
            model=CatBoostClassifier(iterations=250,depth=5,learning_rate=.05,
                                     loss_function="Logloss",random_seed=6182026+f,
                                     thread_count=2,verbose=False,allow_writing_files=False)
            model.fit(matrix[train],y,sample_weight=training_weights(tr))
            cr=[rows[i] for i in calib]
            cs=model.predict_proba(matrix[calib])[:,1].tolist()
            chosen={mode:calibrate(cr,cs,mode=="additive") for mode in thresholds}
            for mode in thresholds:
                thresholds[mode].append(chosen[mode]["threshold"])
            ts=model.predict_proba(matrix[test])[:,1].tolist()
            for i,score in zip(test,ts,strict=True):
                row=rows[i]
                row.setdefault("scores",{})[name]=score
                for mode in thresholds:
                    additive=mode=="additive"
                    row["predictions"][name+"_"+mode+"_calibrated"]=decide(row,score,chosen[mode]["threshold"],additive)
                    for t in (.5,.75,.9):
                        row["predictions"][name+"_"+mode+"_"+str(t)]=decide(row,score,t,additive)
            fresh_scores.append(model.predict_proba(fresh_matrix)[:,1])
            fold_reports.append({"test_fold":f,"calibration_fold":cal,"train":len(train),
                                 "train_positive":sum(y),"calibration_rows":len(calib),
                                 "test_rows":len(test),"chosen":chosen,
                                 "importance":dict(zip(keys,map(float,model.feature_importances_),strict=True))})
        scores=np.mean(fresh_scores,axis=0).tolist()
        for row,score in zip(fresh,scores,strict=True):
            row.setdefault("scores",{})[name]=score
            for mode,values in thresholds.items():
                additive=mode=="additive"
                row["predictions"][name+"_"+mode+"_calibrated"]=decide(row,score,statistics.median(values),additive)
                for t in (.5,.75,.9):
                    row["predictions"][name+"_"+mode+"_"+str(t)]=decide(row,score,t,additive)
        summary[name]={"features":keys,"folds":fold_reports,
                       "fresh_threshold":{k:statistics.median(v) for k,v in thresholds.items()},
                       "fit_seconds":time.perf_counter()-started}
    return summary

def metrics(rows):
    packs=defaultdict(list)
    for r in rows:
        packs[r["pack"]].append(r)
    out={}
    for name,items in sorted(packs.items()):
        report={}
        keys=tuple(items[0]["predictions"])
        if any(set(r["predictions"])!=set(keys) for r in items):
            raise ValueError("incomplete model predictions")
        for p in keys:
            m=confusion(items,[r["predictions"][p] for r in items])
            changes=Counter()
            for r in items:
                actual,base,y=r["predictions"][p],r["static"],r["expected"]
                if actual==base or y is None:
                    continue
                key=("recovered_positive" if y and actual else
                     "lost_positive" if y else
                     "new_false_positive" if actual else "removed_false_positive")
                changes[key]+=1
            m["changes_vs_static"]=dict(changes)
            report[p]=m
        out[name]=report
    return out

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("workload","static","hybrid","rc4-db","evidence","e5-model","wheel",
                 "derinet","derivbase","morphynet","snapshot-manifest","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("report must be new")
    for key,expected in PIN.items():
        if digest(getattr(args,key))!=expected:
            raise ValueError("source hash mismatch: "+key)
    start=time.perf_counter()
    workload=json.loads(args.workload.read_text())
    rows=workload["cases"]
    fresh_path=ROOT/"datasets/quality/rc62-challenge-v1.json"
    fresh=json.loads(fresh_path.read_text())
    old_words={normalize(r[k]) for r in rows for k in ("guess","target")}
    if any(normalize(r[k]) in old_words for r in fresh for k in ("guess","target")):
        raise ValueError("fresh surface overlaps old workload")
    from slovorez import Slovorez
    morph=RussianMorphology()
    # Entire fresh groups excluded on lemma collision before feature inference.
    old_ids=set().union(*(identities(morph,w) for w in sorted({r[k] for r in rows for k in ("guess","target")})))
    excluded={r["group"] for r in fresh if any(identities(morph,r[k])&old_ids for k in ("guess","target"))}
    fresh=[r for r in fresh if r["group"] not in excluded]
    if len(fresh)<60:
        raise ValueError("fresh challenge became too small after lemma separation")
    with ExitStack() as stack:
        lex=stack.enter_context(MaterializedRC4(args.rc4_db))
        store=stack.enter_context(EvidenceStore(args.evidence))
        manifest=json.loads(args.snapshot_manifest.read_text())
        if (store.metadata["manifest"]!=manifest or lex.metadata["evidence_manifest"]!=manifest
                or lex.metadata["base_fingerprint"]!="59d49ebbcf646dbb95bbb6ddd326cc8233251c04842e7cd477013431852b70d2"):
            raise ValueError("baseline identity mismatch")
        current_fingerprint=lex.metadata["fingerprint"]
        encoder=E5Encoder(args.e5_model,max_length=96,batch_size=32)
        segmenter=Slovorez.from_pretrained(providers=["CPUExecutionProvider"])
        matcher=HybridMatcher(lex,morph,Profiles(morph,store,segmenter,encoder))
        source=SourceEvidence((SourceGraph.uder(args.derinet),SourceGraph.uder(args.derivbase),
                               SourceGraph.morphynet(args.morphynet)),morph)
        # Extract old and fresh together for inference batching; labels are
        # never used in feature extraction or model tokenization.
        feature_start=time.perf_counter()
        all_rows=extract(matcher,source,rows+fresh)
        rows,fresh=all_rows[:len(rows)],all_rows[len(rows):]
        feature_seconds=time.perf_counter()-feature_start
        static_mismatches=current_static(rows+fresh,lex,morph)
        history=compare_history(rows,json.loads(args.static.read_text()),json.loads(args.hybrid.read_text()),current_fingerprint)
        print("RC62 SOURCE EPOCH",json.dumps({"snapshot_sha256":manifest["sha256"],
               "rc4_fingerprint":current_fingerprint,"history":history,
               "static_projection_mismatches":static_mismatches},ensure_ascii=False),flush=True)
        folds,groups,train_ids=group_folds(rows,morph)
        if any(identities(morph,r[k])&train_ids for r in fresh for k in ("guess","target")):
            raise ValueError("fresh lemma leakage")
        for row,f in zip(rows,folds,strict=True):
            row["fold"]=f
        add_controls(rows)
        add_controls(fresh)
        fit=fit_experiments(rows,fresh,folds)
        results=metrics(rows+fresh)
        report={"scope":"offline grouped retrospective cross-validation + fresh authored challenge",
                "release_gate":False,"workload_sha256":PIN["workload"],"rc4_fingerprint":current_fingerprint,
                "snapshot_manifest":manifest,"history":history,"static_projection_mismatches":static_mismatches,
                "fresh_sha256":digest(fresh_path),"fresh_excluded_groups":sorted(excluded),
                "fresh_cases":len(fresh),"groups":groups,"models":{"catboost":version("catboost"),
                "slovorez":version("slovorez"),"e5":encoder.fingerprint},
                "feature_seconds":feature_seconds,"fit":fit,"metrics":results,
                "rows":rows+fresh,"total_seconds":time.perf_counter()-start}
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    print("RC62 SUMMARY",json.dumps({k:v for k,v in report.items() if k not in ("rows","fit","metrics")},ensure_ascii=False),flush=True)
    # Compact but complete metrics; per-row details live in the artifact.
    print("RC62 METRICS",json.dumps({pack:{p:[m[k] for k in ("tp","fp","tn","fn","optional_hits")]
                       for p,m in modes.items()} for pack,modes in results.items()},ensure_ascii=False),flush=True)
    print("RC62 THRESHOLDS",json.dumps({n:v["fresh_threshold"] for n,v in fit.items()}),flush=True)

if __name__=="__main__":
    main()
