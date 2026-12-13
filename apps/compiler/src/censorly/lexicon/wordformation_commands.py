"""Native source import, inspect and evaluate with the actual compiler matcher."""
from dataclasses import asdict
import json
from pathlib import Path

from . import Lexicon
from .wordformation import import_wordformation
from ..matching.derivational import DerivationalMatcher
from ..matching import MatchTarget
from ..morphology import analyze_document,load_pipeline
from ..morphology.russian import RussianMorphology
from ..morphology.english import EnglishMorphology
from ..quality.metrics import matching_metrics

def register(commands):
    imp=commands.add_parser("import-wordformation")
    imp.add_argument("--db",type=Path,required=True)
    imp.add_argument("--input",type=Path,required=True)
    imp.add_argument("--source",choices=["uder","morphynet","core-aspect"],required=True)
    imp.add_argument("--lang",choices=["ru","en"],required=True)
    imp.add_argument("--sha256",required=True)
    for name in ("wordformation-candidates","wordformation-benchmark"):
        cmd=commands.add_parser(name)
        cmd.add_argument("--db",type=Path,required=True)
        cmd.add_argument("--lang",choices=["ru","en"],required=True)
        cmd.add_argument("--depth",type=int,choices=[1,2],default=1)
        if name=="wordformation-candidates":
            cmd.add_argument("--pos",required=True)
            cmd.add_argument("lemma")
        else:
            cmd.add_argument("--data",type=Path,required=True)
            cmd.add_argument("--output",type=Path,required=True)

def execute(args):
    if args.command=="import-wordformation":
        print(json.dumps(import_wordformation(args.db,args.input,source=args.source,
              language=args.lang,expected_sha256=args.sha256),ensure_ascii=False,indent=2))
        return
    adapter=RussianMorphology() if args.lang=="ru" else EnglishMorphology()
    with Lexicon(args.db) as graph:
        matcher=DerivationalMatcher(graph,lambda lang,lemma,pos:adapter.forms(lemma,pos),max_depth=args.depth)
        matcher.require_language(args.lang)
        if args.command=="wordformation-candidates":
            target=MatchTarget(args.lang,args.lemma,args.lemma,args.pos,adapter.forms(args.lemma,args.pos))
            report={k:asdict(v) for k,v in matcher.candidates(target).items()}
        else:
            if args.output.resolve() in {args.db.resolve(),args.data.resolve()}:
                raise ValueError("output must be separate")
            nlp=load_pipeline(args.lang)
            rows=[]
            for row in json.loads(args.data.read_text(encoding="utf-8")):
                if row["language"]!=args.lang:
                    continue
                doc=analyze_document(row["text"],args.lang,nlp=nlp)
                token=next(t for t in doc.tokens if t.text==row["target"])
                target=MatchTarget(args.lang,token.text,token.lemma,token.pos,token.forms)
                evidence=matcher.match(row["guess"],target)
                rows.append(dict(row,actual=evidence is not None,lemma=token.lemma,pos=token.pos,
                                 evidence=asdict(evidence) if evidence else None))
            if not rows:
                raise ValueError("empty diagnostic dataset")
            report={"language":args.lang,"depth":args.depth,"matching":matching_metrics(rows),
                    "by_category":{c:matching_metrics([r for r in rows if r["category"]==c])
                                   for c in sorted({r["category"] for r in rows})},"cases":rows}
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
