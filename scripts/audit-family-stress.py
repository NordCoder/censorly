"""Report RC quality on a frozen stress corpus without changing the matcher."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_stress import audit_stress
from censorly.matching.family import FamilyMatcher
from censorly.morphology.russian import RussianMorphology
from censorly.compilation.publication import artifact_bytes, write_exclusive

ROOT=Path(__file__).resolve().parents[1]
DEFAULT=ROOT/"datasets/quality/family-stress-v1.json"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--data",type=Path,default=DEFAULT)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve() in {args.db.resolve(),args.data.resolve()} or args.output.exists() or args.output.is_symlink():
        parser.error("output must be a new independent report")
    raw=args.data.read_bytes()
    start=time.perf_counter()
    with FamilyLexicon(args.db) as lex:
        morph=RussianMorphology()
        report=audit_stress(FamilyMatcher(lex,morph.known_surface_forms),json.loads(raw))
        report["lexicon_policy"]=lex.metadata["policy"]
        report["lexicon_fingerprint"]=lex.metadata["fingerprint"]
    report["corpus_sha256"]=hashlib.sha256(raw).hexdigest()
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("STRESS SUMMARY",json.dumps({k:report[k] for k in (
        "lexicon_policy","lexicon_fingerprint","corpus_sha256","matcher","family_only","pairs",
        "anomalous_pairs","asymmetric_pairs","flag_counts","categories","candidate_breadth","homonym_triads","seconds"
    )},ensure_ascii=False),flush=True)
    for row in report["anomalies"]:
        print("STRESS ANOMALY",json.dumps({k:row[k] for k in (
            "pair","category","expected","flags","failed_directions"
        )}|{"guess":row["forward"]["guess"],"target":row["forward"]["target"],
            "forward":row["forward"]["actual"],"reverse":row["reverse"]["actual"],
            "paths":{k:{"status":v["status"],"lemmas":[e["from"]["lemma"] for e in v["edges"]]+
                ([v["edges"][-1]["to"]["lemma"]] if v["edges"] else [])}
                for k,v in row["evidence"]["native_paths"].items()},
            "shared_families":[{k:f[k] for k in ("source_id","kind","node_count","stable_key")}
                for f in row["evidence"]["shared_families"]]},ensure_ascii=False),flush=True)
    # Diagnostic baseline, not a way to redefine or waive mandatory gates.
    return 0


if __name__=="__main__":
    raise SystemExit(main())
