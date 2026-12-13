"""Import and audit a research-only Russian Wiktionary snapshot."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from itertools import combinations
from pathlib import Path
import time

from censorly.lexicon.wiktionary_evidence import (
    build_evidence, EvidenceStore, pair_evidence, branch_probe, lookup, canonical,
)
from censorly.compilation.publication import write_exclusive, artifact_bytes

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
DATASETS=("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
          "native-derivation-holdout-v4.json","family-stress-v1.json")


def audit(store):
    result={}
    triads=[]
    for name in DATASETS:
        raw=(QUALITY/name).read_bytes()
        rows=[]
        counts=Counter()
        optional=defaultdict(set)
        negative=set()
        seen=set()
        for case in json.loads(raw):
            if case.get("language","ru")!="ru":
                continue
            a,b=case["guess"],case["target"]
            key=tuple(sorted((lookup(a),lookup(b))))
            if case["expected"] is None and key[0]!=key[1]:
                optional[key[0]].add(key[1])
                optional[key[1]].add(key[0])
            elif case["expected"] is False:
                negative.add(key)
            if key in seen:
                continue
            seen.add(key)
            evidence=pair_evidence(store,a,b)
            counts["pairs"]+=1
            counts["both_endpoints"]+=bool(evidence["left_entries"] and evidence["right_entries"])
            counts["related_link"]+=any(r["kind"]=="related" for r in evidence["forward"]+evidence["reverse"])
            counts["derived_link"]+=any(r["kind"]=="derived" for r in evidence["forward"]+evidence["reverse"])
            counts["shared_entry"]+=bool(evidence["shared_entry_ids"])
            rows.append({"guess":a,"target":b,"expected":case["expected"],"category":case.get("category"),**evidence})
        for bridge,leaves in sorted(optional.items()):
            for a,b in combinations(sorted(leaves),2):
                if (a,b) in negative:
                    triads.append({"dataset":name,**branch_probe(store,bridge,a,b)})
        result[name]={"sha256":hashlib.sha256(raw).hexdigest(),"counts":dict(counts),"rows":rows}
    return {"datasets":result,"triads":triads,"scope":"evidence_only",
            "policy_changed":False,"source":store.metadata}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--manifest",type=Path,required=True)
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    paths=[args.input,args.manifest,args.db,args.output]
    if len({p.resolve() for p in paths})!=len(paths) or args.output.exists() or args.output.is_symlink():
        parser.error("input, manifest, DB and new report must be separate")
    start=time.perf_counter()
    report=build_evidence(args.input,args.db,json.loads(args.manifest.read_bytes()))
    print("WIKTIONARY IMPORT",canonical(report),flush=True)
    with EvidenceStore(args.db) as store:
        report=audit(store)
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("WIKTIONARY COVERAGE",canonical({k:v["counts"] for k,v in report["datasets"].items()}),flush=True)
    for row in report["triads"]:
        print("WIKTIONARY TRIAD",canonical(row),flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
