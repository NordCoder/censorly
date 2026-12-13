"""Research article acceptance on actual recorded Wikipedia revisions.

Reuse the existing release article checks. Capture actual revisions once,
lock exact snapshot bytes, then compare both lexicons on the same content.
No articles, answer indices or lexical databases are uploaded by CI.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import runpy
import time

from censorly.articles import fetch_article
from censorly.compilation.publication import artifact_bytes, write_exclusive
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_rc4 import MaterializedRC4
from censorly.morphology import load_pipeline
from censorly.morphology.russian import RussianMorphology

ROOT=Path(__file__).resolve().parents[1]
# Fixed titles/probes, not invented revision IDs. Capture actual API IDs.
SAMPLES=(
    ("penguins","Пингвиновые","пингвин"),
    ("sun","Солнце","солнечный"),
    ("city","Город","городской"),
)


def capture(directory,user_agent):
    if directory.exists() or directory.is_symlink():
        raise ValueError("capture destination must be new")
    directory.mkdir(parents=True)
    records=[]
    manifest=[]
    for ident,title,guess in SAMPLES:
        article=fetch_article("ru",title=title,user_agent=user_agent,
                              full_article=True,max_chars=48000,max_words=3650)
        if article.title!=title:
            raise ValueError("Wikipedia redirected sample to unexpected title")
        data=artifact_bytes(asdict(article),compact=True)
        write_exclusive(directory/(ident+".json"),data)
        records.append({"id":ident,"revision_id":article.revision_id,
                        "sha256":hashlib.sha256(data).hexdigest()})
        manifest.append({"id":ident,"title":title,"revision_id":article.revision_id,
                         "probes":[{"guess":guess,"target":title}]})
    write_exclusive(directory/"snapshots.lock.json",artifact_bytes(records))
    write_exclusive(directory/"manifest.json",artifact_bytes(manifest))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("baseline","candidate","snapshots","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--capture",action="store_true")
    parser.add_argument("--user-agent")
    args=parser.parse_args()
    if args.capture and not args.user_agent:
        parser.error("capture requires descriptive User-Agent")
    if len({p.resolve() for p in (args.baseline,args.candidate,args.snapshots,args.output)})!=4 or args.output.exists() or args.output.is_symlink():
        parser.error("paths must be distinct and report new")
    start=time.perf_counter()
    report={"scope":"research_real_articles","release_gate_passed":False,"article_passed":False,"articles":[]}
    release=runpy.run_path(str(ROOT/"scripts/accept-family-release.py"))
    try:
        if args.capture:
            capture(args.snapshots,args.user_agent)
        manifest=release["load_samples"](args.snapshots/"manifest.json")
        # A reviewed manifest with the fixed samples is required; probes
        # cannot disappear when a new revision is captured.
        required={(i,t,g) for i,t,g in SAMPLES}
        actual={(r["id"],r["title"],p["guess"]) for r in manifest for p in r.get("probes",[])
                if p.get("target")==r["title"]}
        if not required<=actual or len(manifest)!=len(SAMPLES):
            raise ValueError("missing required article occurrence probes")
        report["manifest_sha256"]=hashlib.sha256((args.snapshots/"manifest.json").read_bytes()).hexdigest()
        schema=release["load_json"](ROOT/"contracts/puzzle.schema.json")
        morph=RussianMorphology()
        nlp=load_pipeline("ru")
        with FamilyLexicon(args.baseline) as old, MaterializedRC4(args.candidate) as new:
            if new.metadata["base_fingerprint"]!=old.metadata["fingerprint"]:
                raise ValueError("candidate built from different baseline")
            report["baseline_fingerprint"]=old.metadata["fingerprint"]
            report["candidate_fingerprint"]=new.metadata["fingerprint"]
            for row,article,digest in release["snapshots"](args.snapshots,False,None,manifest):
                item={"id":row["id"],"revision_id":article.revision_id,"snapshot_sha256":digest}
                item["baseline"]=release["article_report"](row,article,digest,old,morph,nlp,schema)
                item["candidate"]=release["article_report"](row,article,digest,new,morph,nlp,schema)
                report["articles"].append(item)
            report["article_passed"]=len(report["articles"])==len(SAMPLES) and all(
                r["candidate"]["passed"] for r in report["articles"])
    except (ValueError,OSError,RuntimeError,KeyError) as exc:
        report["setup_error"]=str(exc)
    report["seconds"]=time.perf_counter()-start
    write_exclusive(args.output,artifact_bytes(report))
    print("RC4 ARTICLE ACCEPTANCE",json.dumps(report,ensure_ascii=False),flush=True)
    return 0 if report["article_passed"] else 1


if __name__=="__main__":
    raise SystemExit(main())
