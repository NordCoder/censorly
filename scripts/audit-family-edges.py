"""Evaluate RC4.5 edge quarantine on the pinned research snapshot."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.wiktionary_evidence import EvidenceStore
from censorly.lexicon.family_edges import compare_edges
from censorly.matching.family import FamilyMatcher
from censorly.morphology.russian import RussianMorphology
from censorly.compilation.publication import artifact_bytes, write_exclusive

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
DATASETS=("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
          "native-derivation-holdout-v4.json","family-stress-v1.json")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--evidence",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.exists() or args.output.is_symlink() or len({p.resolve() for p in
           (args.db,args.evidence,args.output)})!=3 or args.output.resolve() in {
               (QUALITY/name).resolve() for name in DATASETS}:
        parser.error("output must be new and independent")
    data={}
    hashes={}
    for name in DATASETS:
        raw=(QUALITY/name).read_bytes()
        data[name]=json.loads(raw)
        hashes[name]=hashlib.sha256(raw).hexdigest()
    start=time.perf_counter()
    with FamilyLexicon(args.db) as lex, EvidenceStore(args.evidence) as evidence:
        morph=RussianMorphology()
        report=compare_edges(FamilyMatcher(lex,morph.known_surface_forms),lex,evidence,
                             morph.known_surface_forms,data)
        report["lexicon_policy"]=lex.metadata["policy"]
        report["lexicon_fingerprint"]=lex.metadata["fingerprint"]
        report["evidence_manifest"]=evidence.metadata["manifest"]
    report["corpus_sha256"]=hashes
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("EDGE EVIDENCE",json.dumps(report["edge_evidence"],ensure_ascii=False),flush=True)
    for mode,policy in report["policies"].items():
        compact={name:{k:v for k,v in stats.items() if k not in {"changes","categories"}}
                 for name,stats in policy["datasets"].items()}
        print("EDGE POLICY",mode,json.dumps({"datasets":compact,"topology":policy["topology"],
              "breadth":policy["breadth"],"triads":policy["homonym_triads"],
              "asymmetric_pairs":policy["stress_asymmetric_pairs"]},ensure_ascii=False),flush=True)
        for name,stats in policy["datasets"].items():
            for row in stats["changes"]:
                print("EDGE CHANGE",mode,name,json.dumps({k:v for k,v in row.items()
                    if k!="baseline_witness"},ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()
