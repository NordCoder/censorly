"""Quality and source-import command entrypoints."""

from contextlib import ExitStack
import json
from pathlib import Path

from ..disambiguation.embeddings import E5Encoder, VectorCache
from ..lexicon import Lexicon
from ..lexicon.ruwordnet_db import import_database
from ..lexicon.derivbase import import_derivbase, CHECKSUM
from ..lexicon.wiktionary import import_wiktionary
from ..matching import MatchingPolicy
from .runner import evaluate, read_cases, summarize


def register(commands):
    bench = commands.add_parser("benchmark",help="measure real linguistic quality")
    bench.add_argument("--db",type=Path,required=True)
    bench.add_argument("--data",type=Path,required=True)
    bench.add_argument("--lang",choices=["ru","en"],required=True)
    bench.add_argument("--policy",type=Path)
    bench.add_argument("--e5-model",type=Path)
    bench.add_argument("--cache",type=Path)
    bench.add_argument("--output",type=Path,required=True)
    bench.add_argument("--supplemental-derivations",action="store_true")
    bench.add_argument("--supplemental-synonyms",action="store_true")
    bench.add_argument("--lemmatized-lesk",action="store_true")
    wiki = commands.add_parser("import-wiktionary",help="import conservative reciprocal Wiktionary synonyms")
    wiki.add_argument("--db",type=Path,required=True)
    wiki.add_argument("--input",type=Path,required=True)
    wiki.add_argument("--lang",choices=["ru","en"],required=True)
    wiki.add_argument("--edition",choices=["ru","en"],required=True)
    wiki.add_argument("--version",required=True)
    wiki.add_argument("--sha256",required=True)
    deriv = commands.add_parser("import-derivbase",help="import direct UDer DerivBase.Ru candidates")
    deriv.add_argument("--db",type=Path,required=True)
    deriv.add_argument("--input",type=Path,required=True)
    deriv.add_argument("--sha256",default=CHECKSUM)
    ru = commands.add_parser("import-ruwordnet-db",help="import upstream 2021 SQLite conversion")
    ru.add_argument("--db",type=Path,required=True)
    ru.add_argument("--input",type=Path,required=True)
    ru.add_argument("--sha256")
    ru.add_argument("--allow-dangling",action="store_true")


def execute(args):
    if args.command == "import-wiktionary":
        result = import_wiktionary(args.db,args.input,args.lang,version=args.version,
                                   expected_sha256=args.sha256,edition=args.edition)
    elif args.command == "import-derivbase":
        result = import_derivbase(args.db,args.input,expected_sha256=args.sha256)
    elif args.command == "import-ruwordnet-db":
        result = import_database(args.db,args.input,expected_sha256=args.sha256,
                                 allow_dangling=args.allow_dangling)
    else:
        if args.cache and (not args.e5_model or args.cache.resolve()==args.db.resolve()):
            raise ValueError("cache requires E5 and a separate database")
        if args.output.resolve() in {args.db.resolve(),args.data.resolve()} or (
            args.cache and args.output.resolve()==args.cache.resolve()):
            raise ValueError("report output must be separate from input databases and cases")
        with ExitStack() as stack:
            graph = stack.enter_context(Lexicon(args.db))
            encoder = E5Encoder(args.e5_model) if args.e5_model else None
            cache = stack.enter_context(VectorCache(args.cache)) if args.cache else None
            report = evaluate(graph,read_cases(args.data),args.lang,
                       policy=MatchingPolicy.load(args.policy) if args.policy else None,
                       encoder=encoder,cache=cache,supplemental_derivations=args.supplemental_derivations,
                       supplemental_synonyms=args.supplemental_synonyms,
                       lemmatized_lesk=args.lemmatized_lesk)
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        result = summarize(report)
    print(json.dumps(result,ensure_ascii=False,indent=2))
