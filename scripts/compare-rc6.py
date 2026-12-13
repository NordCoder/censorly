"""Join reports only after verifying identical inputs and full case coverage."""
import argparse
from collections import defaultdict, Counter
import hashlib
import json
from pathlib import Path

def ratio(a,b):
    return a/b if b else None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("workload","static","hybrid","output"):
        p.add_argument("--"+name,type=Path,required=True)
    args=p.parse_args()
    raw=args.workload.read_bytes()
    workload=json.loads(raw)
    digest=hashlib.sha256(raw).hexdigest()
    static=json.loads(args.static.read_text())
    hybrid=json.loads(args.hybrid.read_text())
    if static["mode"]!="static" or hybrid["mode"]!="hybrid":
        raise ValueError("wrong engine reports")
    if any(r["workload_sha256"]!=digest for r in (static,hybrid)):
        raise ValueError("different workload")
    if static["rc4_fingerprint"]!=hybrid["rc4_fingerprint"]:
        raise ValueError("different baseline fingerprints")
    ids=[r["id"] for r in workload["cases"]]
    if any([p["id"] for p in r["predictions"]]!=ids for r in (static,hybrid)):
        raise ValueError("missing or reordered case predictions")
    by_pack=defaultdict(Counter)
    changes=[]
    for row,a,b in zip(workload["cases"],static["predictions"],hybrid["predictions"],strict=True):
        if a["actual"]==b["actual"]:
            continue
        y=row["expected"]
        key=("optional_change" if y is None else
             "recovered_positive" if y and b["actual"] else
             "lost_positive" if y else
             "new_false_positive" if b["actual"] else "removed_false_positive")
        by_pack[row["pack"]][key]+=1
        changes.append({**row,"static":a["actual"],"hybrid":b["actual"],"hybrid_reason":b["reason"],"change":key})
    load=[]
    for a,b in zip(static["load"],hybrid["load"],strict=True):
        if a["id"]!=b["id"] or a["occurrences"]!=b["occurrences"]:
            raise ValueError("different article workloads")
        if any(a[p]["queries"]!=b[p]["queries"] for p in ("cold","warm")):
            raise ValueError("different query schedule")
        load.append({"id":a["id"],"static":a,"hybrid":b,
                     "hybrid_vs_static_p95":{p:ratio(b[p]["p95_ms"],a[p]["p95_ms"]) for p in ("cold","warm")},
                     "hybrid_vs_static_prep":ratio(b["prep"]["seconds"],a["prep"]["seconds"]),
                     "static_index_proxy_bytes":a["index_size"]["json_bytes"],
                     "hybrid_index_proxy_bytes":b["index_size"]["json_bytes"]+b["index_size"]["vector_float32_bytes"]})
    report={"scope":"offline research only; generated/silver packs reported separately",
            "release_gate":False,"workload_sha256":digest,"corpus":workload["metadata"],
            "quality":{k:{"static":v,"hybrid":hybrid["quality"][k],"paired_changes":dict(by_pack[k])}
                       for k,v in static["quality"].items()},"load":load,"changes":changes}
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False)
    print("RC6 COMPARISON",json.dumps({k:v for k,v in report.items() if k!="changes"},ensure_ascii=False),flush=True)

if __name__=="__main__":
    main()
