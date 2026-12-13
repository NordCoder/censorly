"""Run the v4 quality gates and optionally compile pinned Wikipedia revisions.

Use local snapshots for repeatable release acceptance. The public sample
manifest may be fetched once, then reused with its SHA-256 lock.
No puzzle contents or lexical database are published by this script.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from jsonschema import ValidationError

from censorly.articles import Article, fetch_article
from censorly.compilation import compile_article, CompileOptions
from censorly.compilation.acceptance import assess_cases, accepted, assess_artifact
from censorly.compilation.publication import artifact_bytes, write_exclusive
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.matching.family import FamilyMatcher
from censorly.morphology import load_pipeline
from censorly.morphology.russian import RussianMorphology
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[1]
QUALITY=ROOT/"datasets/quality"
SCHEMA=ROOT/"contracts/puzzle.schema.json"
SAMPLES=ROOT/"datasets/quality/wiki-family-v4.json"


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load_samples(path):
    manifest=load_json(path)
    if not isinstance(manifest,list) or not 3<=len(manifest)<=12:
        raise ValueError("acceptance requires 3–12 pinned samples")
    import re
    ids=set()
    revisions=set()
    titles=set()
    for row in manifest:
        if (not isinstance(row,dict) or not isinstance(row.get("id"),str)
                or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}",row["id"])
                or not isinstance(row.get("title"),str) or not row["title"].strip()
                or type(row.get("revision_id")) is not int or row["revision_id"]<1
                or row["id"] in ids or row["revision_id"] in revisions or row["title"] in titles):
            raise ValueError("invalid or duplicate acceptance sample")
        ids.add(row["id"])
        revisions.add(row["revision_id"])
        titles.add(row["title"])
    return manifest


def snapshots(directory, fetch, user_agent, manifest):

    directory.mkdir(parents=True,exist_ok=True)
    lock=directory/"snapshots.lock.json"
    if fetch:
        if lock.exists() or any((directory/(r["id"]+".json")).exists() for r in manifest):
            raise ValueError("snapshot destination already contains data")
        articles=[]
        for row in manifest:
            article=fetch_article("ru",revision_id=row["revision_id"],user_agent=user_agent,
                                  full_article=True,max_chars=48000,max_words=3650)
            if article.title!=row["title"]:
                raise ValueError("pinned Wikipedia title mismatch")
            data=artifact_bytes(asdict(article),compact=True)
            articles.append((row,article,data))
        records=[]
        for row,article,data in articles:
            path=directory/(row["id"]+".json")
            write_exclusive(path,data)
            records.append({"id":row["id"],"revision_id":article.revision_id,"sha256":digest(data)})
        write_exclusive(lock,artifact_bytes(records))
    locked=load_json(lock)
    if len(locked)!=len(manifest) or {r["id"] for r in locked}!={r["id"] for r in manifest}:
        raise ValueError("incomplete sample lock")
    by_id={r["id"]:r for r in locked}
    for row in manifest:
        data=(directory/(row["id"]+".json")).read_bytes()
        record=by_id[row["id"]]
        article=Article(**json.loads(data))
        if (record["sha256"]!=digest(data) or article.revision_id!=row["revision_id"]
                or record["revision_id"]!=article.revision_id or article.title!=row["title"]
                or article.language!="ru" or article.provider!="wikipedia"):
            raise ValueError("sample snapshot identity mismatch")
        yield row,article,record["sha256"]


def runtime_check(data):
    # Feed the exact bytes into the real Sites decoder using Node. No HTTP,
    # no D1, no output of private article or answer index.
    module=(ROOT/"sites/game.mjs").as_uri()
    js=f"""import {{decodePuzzle}} from {json.dumps(module)};
import {{readFileSync}} from 'node:fs';
import {{createHash}} from 'node:crypto';
const p=await decodePuzzle(readFileSync(0));
const keys=Object.keys(p.answerIndex).map(key=>[Buffer.from(key),key]).sort((a,b)=>Buffer.compare(a[0],b[0]));
const hash=createHash('sha256'); let postings=0;
for(const [,key] of keys){{
  const ids=p.answerIndex[key]; postings+=ids.length;
  hash.update(key+'\\0'+ids.slice().sort((a,b)=>a-b).join(',')+'\\n','utf8');
}}
console.log(JSON.stringify({{tokens:p.tokens.length,answers:keys.length,postings,index_sha256:hash.digest('hex')}}));
"""
    result=subprocess.run(["node","--input-type=module","-e",js],input=data,
                          capture_output=True,timeout=60,check=False)
    if result.returncode:
        raise ValueError("Sites decoder rejected serialized artifact")
    return json.loads(result.stdout)


def article_report(row, article, snapshot_hash, lex, morph, nlp, schema):
    result={"id":row["id"],"revision_id":article.revision_id,"snapshot_sha256":snapshot_hash,
            "words":len(article.body.split()),"characters":len(article.body),"passed":False}
    start=time.perf_counter()
    try:
        # Keep the actual runtime budget. A long article that exceeds it
        # must fail the gate, not be silently shortened or pruned.
        if result["words"]<1000 or not article.headings:
            raise ValueError("sample lacks long sectioned body")
        def compile_once():
            return compile_article(article,None,None,None,schema,
                options=CompileOptions(max_tokens=10000,max_postings=1000000),
                nlp=nlp,family_matcher=FamilyMatcher(lex,morph.known_surface_forms),
                russian_morphology=morph)
        puzzle=compile_once()
        info,wire=assess_artifact(puzzle,schema)
        result.update(info)
        second=compile_once()
        if artifact_bytes(puzzle,compact=True)!=artifact_bytes(second,compact=True):
            raise ValueError("non-deterministic compilation")
        result["deterministic"]=True
        if not wire:
            raise ValueError("no artifact format satisfies Sites limits")
        for name,data in wire.items():
            decoded=runtime_check(data)
            if decoded!={"tokens":info["tokens"],"answers":info["answers"],"postings":info["logical_postings"],
                         "index_sha256":info["index_sha256"]}:
                raise ValueError("Sites decoded answer relation differs")
            result["formats"][name]["sites_decoder_ok"]=True
        # A real article occurrence check, not just a pair-level graph test.
        for probe in row.get("probes",[]):
            targets=[t["id"] for t in puzzle["tokens"]
                     if normalize(t["text"])==normalize(probe["target"]) and not t["initiallyVisible"]]
            hits=set(puzzle["answerIndex"].get(normalize(probe["guess"]),[]))
            if not targets or not set(targets)<=hits:
                raise ValueError("required real article occurrence not matched")
        result["passed"]=True
    except (ValueError,ValidationError,RuntimeError,OSError,subprocess.TimeoutExpired) as exc:
        result["error"]=str(exc)
    finally:
        result["seconds"]=time.perf_counter()-start
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--snapshots",type=Path)
    parser.add_argument("--sample-manifest",type=Path,default=SAMPLES,
                        help="reviewed public sample revision manifest")
    parser.add_argument("--fetch",action="store_true")
    parser.add_argument("--user-agent",default=os.environ.get("CENSORLY_WIKI_USER_AGENT"))
    args=parser.parse_args()
    if args.fetch and not args.snapshots:
        parser.error("--fetch requires --snapshots")
    if args.fetch and not args.user_agent:
        parser.error("set CENSORLY_WIKI_USER_AGENT with contact information")
    if args.output.exists() or args.output.is_symlink() or args.output.resolve()==args.db.resolve():
        parser.error("output must be a new report")
    samples=load_samples(args.sample_manifest) if args.snapshots else []
    report={"scope":"full" if args.snapshots else "lexical_only","datasets":{},"articles":[],
            "sample_manifest_sha256":digest(args.sample_manifest.read_bytes()) if args.snapshots else None}
    with FamilyLexicon(args.db) as lex:
        morph=RussianMorphology()
        matcher=FamilyMatcher(lex,morph.known_surface_forms)
        report["lexicon_fingerprint"]=lex.metadata["fingerprint"]
        report["lexicon_policy"]=lex.metadata["policy"]
        required=("family-v4.json","family-v4-boundary.json")
        historical=("native-derivation-v3.json","native-derivation-holdout-v4.json")
        for name in required+historical:
            assessed=assess_cases(matcher,load_json(QUALITY/name))
            # Historical labels are reported, not silently rewritten and
            # not treated as identical to the new homonym policy.
            assessed["required"]=name in required
            report["datasets"][name]=assessed
            for row in assessed["misses"]:
                print("ACTUAL MATCHER MISMATCH",name,json.dumps({
                    k:row[k] for k in ("id","guess","target","expected","actual","evidence","shared_family_count","candidate_count")
                },ensure_ascii=False),flush=True)
        report["lexical_passed"]=all(accepted(report["datasets"][name]) for name in required)
        if args.snapshots:
            try:
                nlp=load_pipeline("ru")
                schema=load_json(SCHEMA)
                for row,article,checksum in snapshots(args.snapshots,args.fetch,args.user_agent,samples):
                    result=article_report(row,article,checksum,lex,morph,nlp,schema)
                    report["articles"].append(result)
            except (ValueError,OSError,KeyError) as exc:
                report["article_setup_error"]=str(exc)
    report["article_passed"]=bool(args.snapshots and len(report["articles"])==len(samples)
                                   and all(r["passed"] for r in report["articles"]))
    report["release_gate_passed"]=report["lexical_passed"] and report["article_passed"]
    write_exclusive(args.output,artifact_bytes(report))
    print("FAMILY RELEASE",json.dumps({"scope":report["scope"],"lexical_passed":report["lexical_passed"],
          "article_passed":report["article_passed"],"release_gate_passed":report["release_gate_passed"],
          "datasets":{k:v["matcher"] for k,v in report["datasets"].items()},
          "articles":[{"id":r["id"],"passed":r["passed"],"words":r["words"]} for r in report["articles"]]},
          ensure_ascii=False))
    return 0 if report["lexical_passed"] and (not args.snapshots or report["article_passed"]) else 1


if __name__=="__main__":
    raise SystemExit(main())
