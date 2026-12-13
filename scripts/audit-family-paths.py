"""Run RC4.2 typed path experiments against a frozen materialized RC3 baseline."""
import argparse
import hashlib
import json
from pathlib import Path
import time

from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_siblings import compare_siblings
from censorly.lexicon.family_paths import TypedPathIndex, aspect_pairs, POLICIES
import sqlite3
from contextlib import closing
from censorly.lexicon.family_stress import validate_corpus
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
    parser.add_argument("--native-db",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    paths=[QUALITY/name for name in DATASETS]
    if args.output.exists() or args.output.is_symlink() or args.output.resolve() in {
        args.db.resolve(),args.native_db.resolve(),*(p.resolve() for p in paths)
    }:
        parser.error("output must be a new independent report")
    datasets={}
    hashes={}
    for path in paths:
        raw=path.read_bytes()
        datasets[path.name]=json.loads(raw)
        hashes[path.name]=hashlib.sha256(raw).hexdigest()
    validate_corpus(datasets["family-stress-v1.json"])
    start=time.perf_counter()
    with closing(sqlite3.connect(args.native_db.resolve().as_uri()+"?mode=ro",uri=True)) as native:
        native.row_factory=sqlite3.Row
        pairs,provenance=aspect_pairs(native)
    with FamilyLexicon(args.db) as lex:
        morph=RussianMorphology()
        report=compare_siblings(FamilyMatcher(lex,morph.known_surface_forms),
                                TypedPathIndex(lex.db,pairs,provenance),datasets,policies=POLICIES)
        report["lexicon_policy"]=lex.metadata["policy"]
        report["lexicon_fingerprint"]=lex.metadata["fingerprint"]
    report["corpus_sha256"]=hashes
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("TYPED PATH TOPOLOGY",json.dumps({k:report[k] for k in (
        "scope","lexicon_policy","lexicon_fingerprint","corpus_sha256","topology","seconds"
    )},ensure_ascii=False),flush=True)
    for name,policy in report["policies"].items():
        compact={label:{k:v for k,v in result.items() if k not in {"changes","categories"}}
                 for label,result in policy["datasets"].items()}
        print("TYPED PATH POLICY",name,json.dumps({"datasets":compact,"breadth":policy["breadth"],
              "homonym_triads":policy["homonym_triads"],"stress_asymmetric_pairs":policy["stress_asymmetric_pairs"]},
              ensure_ascii=False),flush=True)
        for label,result in policy["datasets"].items():
            for row in result["changes"]:
                print("TYPED PATH CHANGE",name,label,json.dumps(row,ensure_ascii=False),flush=True)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
