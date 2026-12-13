"""Compare exact grouped v2 with expanded v1 (private artifacts stay local)."""
import argparse
import gzip
import json
from pathlib import Path
import time

from censorly.answer_index import factorize, expand_groups
from censorly.validation import validate_puzzle


def sizes(value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")
    return {"bytes":len(raw),"gzip_bytes":len(gzip.compress(raw,mtime=0))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--schema",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    if args.output.resolve() in {args.input.resolve(),args.schema.resolve()}:
        parser.error("output overlaps input")
    schema=json.loads(args.schema.read_text())
    puzzle=json.loads(args.input.read_text())
    validate_puzzle(puzzle,schema)
    start=time.perf_counter()
    packed=factorize(puzzle)
    encode_seconds=time.perf_counter()-start
    start=time.perf_counter()
    restored=expand_groups(packed["answerGroups"])
    decode_seconds=time.perf_counter()-start
    if restored!={key:sorted(ids) for key,ids in puzzle["answerIndex"].items()}:
        raise ValueError("grouped index changed matches")
    validate_puzzle(packed,schema)
    before,after=sizes(puzzle),sizes(packed)
    report={"tokens":len(puzzle["tokens"]),"answers":len(restored),
            "logical_postings":sum(map(len,restored.values())),
            "groups":len(packed["answerGroups"]),
            "stored_token_ids":sum(len(g["tokenIds"]) for g in packed["answerGroups"]),
            "expanded":before,"grouped":after,
            "raw_saving_fraction":1-after["bytes"]/before["bytes"],
            "gzip_saving_fraction":1-after["gzip_bytes"]/before["gzip_bytes"],
            "encode_seconds":encode_seconds,"decode_seconds":decode_seconds,
            "sites_byte_limit":8*1024*1024,"sites_logical_limit":1_000_000}
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print("FACTOR INDEX",json.dumps(report))


if __name__=="__main__":
    main()
