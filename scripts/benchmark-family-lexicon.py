"""Exercise the actual materialized index, not a query-time NLP approximation."""
import argparse
import json
from pathlib import Path
import time

from censorly.lexicon.family_builder import FamilyLexicon
from censorly.normalization import normalize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--data",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args = parser.parse_args()
    if args.output.resolve() in {args.db.resolve(),args.data.resolve()}:
        parser.error("output must be separate")
    cases = json.loads(args.data.read_text(encoding="utf-8"))
    rows = []
    with FamilyLexicon(args.db) as lex:
        start = time.perf_counter()
        for case in cases:
            a = set(lex.families(case["guess"]))
            b = set(lex.families(case["target"]))
            actual = bool(a & b) or normalize(case["guess"])==normalize(case["target"])
            rows.append(dict(case,actual=actual,shared_family_count=len(a & b)))
        report = {"fingerprint":lex.metadata["fingerprint"],
                  "lookup_seconds":time.perf_counter()-start,
                  "cases":rows,
                  "positives":sum(r["expected"] is True for r in rows),
                  "positive_hits":sum(r["expected"] is True and r["actual"] for r in rows),
                  "negatives":sum(r["expected"] is False for r in rows),
                  "false_positives":sum(r["expected"] is False and r["actual"] for r in rows)}
    args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("MATERIALIZED FAMILY",json.dumps({k:v for k,v in report.items() if k!="cases"},ensure_ascii=False))
    print("MATERIALIZED MISSES",json.dumps([r for r in rows if r["expected"] is not None and
          r["expected"] != r["actual"]],ensure_ascii=False))


if __name__=="__main__":
    main()
