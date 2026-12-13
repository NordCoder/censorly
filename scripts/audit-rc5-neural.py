"""Run RC5 wave 2 with actual Slovorez and local E5 ONNX inference."""
import argparse
from collections import defaultdict, Counter
from contextlib import ExitStack
from importlib.metadata import version
import hashlib
import json
from pathlib import Path
import re
import runpy
import time

from censorly.lexicon.rc5_neural import (
    parse_roots, known_lemmas, pair_features, predict, calibrate,
    predictions, confusion, grouped_bootstrap,
)
from censorly.lexicon.family_stress import validate_corpus
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_rc4 import MaterializedRC4
from censorly.lexicon.rc5_sources import SourceGraph
from censorly.matching.family import FamilyMatcher
from censorly.morphology.russian import RussianMorphology
from censorly.disambiguation.embeddings import E5Encoder
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[1]
WAVE1=runpy.run_path(str(ROOT/"scripts/audit-rc5-sources.py"))
FRESH="rc5-wave2-v1.json"
CALIBRATION="rc5-wave1-v1.json:dev"
WHEEL_SHA="a134bf1ee0bbfcaa121afdc889de90d3f127efb3da0f44a05e7801521a162857"

def model_features(data,morph,e5):
    from slovorez import Slovorez
    if version("slovorez")!="0.2.0":
        raise ValueError("unexpected Slovorez release")
    model=Slovorez.from_pretrained()
    surfaces=sorted({r[k] for rows in data.values() for r in rows for k in ("guess","target")})
    analyses={word:known_lemmas(morph.analyzer,word) for word in surfaces}
    lemmas=sorted({lemma for values in analyses.values() for lemma in values})
    if not lemmas:
        raise ValueError("no dictionary lemmas")
    roots={}
    skipped=Counter()
    for word in lemmas:
        if not re.fullmatch(r"[а-яё]+",word) or len(word)>64:
            skipped["unsupported_input"]+=1
            continue
        result=model.predict(word)
        if not result:
            skipped["no_prediction"]+=1
            continue
        if len(result)!=1:
            raise ValueError("Slovorez returned unexpected token count")
        record=result[0]
        if record.get("model")!="slovorez-flash":
            raise ValueError("unexpected model identity: "+str(record.get("model")))
        roots[word]=parse_roots(record,word)
    if not roots or sum(bool(v) for v in roots.values())==0:
        raise ValueError("model did not generate any roots")
    encoded=e5.encode(lemmas,role="passage")
    vectors=dict(zip(lemmas,encoded,strict=True))
    for rows in data.values():
        for row in rows:
            row["neural"]=pair_features(analyses[row["guess"]],analyses[row["target"]],roots,vectors)
    return {"surfaces":len(surfaces),"known_surfaces":sum(bool(v) for v in analyses.values()),
            "unique_lemmas":len(lemmas),"root_predictions":len(roots),
            "root_nonempty":sum(bool(v) for v in roots.values()),
            "skipped":dict(skipped),"e5_vectors":len(vectors)}

def score(rows,baseline,chosen,*,bootstrap=False):
    for row in rows:
        row.setdefault("wave2",{})[baseline]=predictions(row,baseline,chosen)
    modes=tuple(rows[0]["wave2"][baseline])
    groups=defaultdict(list)
    for row in rows:
        groups[row.get("category","mandatory")].append(row)
    report={}
    for mode in modes:
        values=[r["wave2"][baseline][mode] for r in rows]
        m=confusion(rows,values)
        m["categories"]={k:confusion(g,[r["wave2"][baseline][mode] for r in g])
                         for k,g in sorted(groups.items())}
        changed=[r for r,v in zip(rows,values) if r["predictions"][baseline]!=v]
        m["changes"]={k:sum(r["expected"] is label and r["wave2"][baseline][mode] is pred for r in changed)
                      for k,label,pred in (("recovered_positive",True,True),
                                           ("lost_positive",True,False),
                                           ("new_false_positive",False,True),
                                           ("removed_false_positive",False,False))}
        directions={(r["guess"],r["target"]):v for r,v in zip(rows,values)}
        m["asymmetric_pairs"]=sum(v!=directions.get((b,a),v) for (a,b),v in directions.items())//2
        if bootstrap:
            m["cluster_interval_95"]=grouped_bootstrap(rows,values)
        report[mode]=m
    return {"policies":report,"coverage":{
        k:sum(r["neural"][k] for r in rows) for k in ("root_covered","semantic_covered")},
        "candidate_misses":[{k:r[k] for k in ("id","guess","target","category")}
                             for r in rows if r["expected"] is True and not r["wave2"][baseline]["fixed_candidate_pool"]]}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("derinet","derivbase","morphynet","rc3-db","rc4-db","e5-model","wheel","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    args=parser.parse_args()
    start=time.perf_counter()
    if args.output.exists() or args.output.is_symlink():
        raise ValueError("report output must be new")
    digest=WAVE1["digest"]
    actual={key:digest(getattr(args,key)) for key in WAVE1["PIN"]}
    if actual!=WAVE1["PIN"] or digest(args.wheel)!=WHEEL_SHA:
        raise ValueError("source or wheel hash mismatch")
    graphs=[SourceGraph.uder(args.derinet),SourceGraph.uder(args.derivbase),
            SourceGraph.morphynet(args.morphynet)]
    data,hashes=WAVE1["load_cases"]()
    fresh=ROOT/"datasets/quality"/FRESH
    data[FRESH]=json.loads(fresh.read_text(encoding="utf-8"))
    validate_corpus(data[FRESH])
    hashes[FRESH]=digest(fresh)
    old_surfaces={normalize(r[k]) for name,rows in data.items() if name!=FRESH
                  for r in rows for k in ("guess","target")}
    new_surfaces={normalize(r[k]) for r in data[FRESH] for k in ("guess","target")}
    overlap=sorted(old_surfaces&new_surfaces)
    with ExitStack() as stack:
        lex=stack.enter_context(FamilyLexicon(args.rc3_db))
        rc4=stack.enter_context(MaterializedRC4(args.rc4_db))
        if rc4.metadata.get("base_fingerprint")!=lex.metadata["fingerprint"]:
            raise ValueError("RC4/RC3 baseline mismatch")
        morph=RussianMorphology()
        old=FamilyMatcher(lex,morph.known_surface_forms)
        new=FamilyMatcher(rc4,morph.known_surface_forms)
        rows=WAVE1["evaluate"](graphs,morph,old,new,data)
        e5=E5Encoder(args.e5_model,max_length=64,batch_size=32)
        info=model_features(rows,morph,e5)
        report={"scope":"offline pair projection; real neural models and RC3/RC4 matchers",
                "release_gate":False,"sources":actual,"corpora":hashes,"overlap":overlap,
                "rc3_fingerprint":lex.metadata["fingerprint"],
                "rc4_fingerprint":rc4.metadata["fingerprint"],
                "models":{"slovorez":{"version":version("slovorez"),"wheel_sha256":WHEEL_SHA,
                                      "model":"slovorez-flash"},
                          "e5":{"fingerprint":e5.fingerprint,"files":{
                              name:digest(args.e5_model/name) for name in ("model.onnx","tokenizer.json")}}},
                "packages":{k:version(k) for k in ("pymorphy3","pymorphy3-dicts-ru","onnxruntime","tokenizers","numpy")},
                "inference":info,"baselines":{}}
        for baseline in ("rc3","rc4"):
            chosen=calibrate(rows[CALIBRATION],baseline)
            results={name:score(items,baseline,chosen,bootstrap=name==FRESH)
                     for name,items in rows.items()}
            report["baselines"][baseline]={"thresholds":chosen,"datasets":results}
    # All rows are authored corpora. Do not retain native dictionary IDs.
    for items in rows.values():
        for row in items:
            for evidence in row["evidence"].values():
                evidence.pop("witnesses",None)
    report["rows"]=rows
    report["seconds"]=time.perf_counter()-start
    args.output.parent.mkdir(parents=True,exist_ok=True)
    with args.output.open("x",encoding="utf-8") as stream:
        json.dump(report,stream,ensure_ascii=False,indent=2,allow_nan=False)
    summary={k:v for k,v in report.items() if k not in ("rows","baselines")}
    summary["baselines"]={b:{
        "thresholds":v["thresholds"],
        "datasets":{name:{p:[m[k] for k in ("tp","fp","tn","fn","optional_hits")]
                          for p,m in d["policies"].items()}
                    for name,d in v["datasets"].items()}}
        for b,v in report["baselines"].items()}
    print("RC5 WAVE2 SUMMARY",json.dumps(summary,ensure_ascii=False,allow_nan=False),flush=True)
    # Detailed new corpus errors in job logs, no need to unpack private ZIP.
    for row in rows[FRESH]:
        if row["expected"] is not None:
            print("RC5 WAVE2 CASE",json.dumps({k:row[k] for k in
                ("id","group","guess","target","expected","category","neural","wave2")},
                ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
