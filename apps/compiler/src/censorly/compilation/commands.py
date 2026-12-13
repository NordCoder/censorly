"""Explicit local snapshot, compile and batch workflows."""

from contextlib import ExitStack
from dataclasses import asdict
import json
import os
from pathlib import Path
import time
import gzip

from ..articles import Article,fetch_article
from ..answer_index import factorize
from ..validation import validate_puzzle
from ..disambiguation import ContextResolver
from ..disambiguation.embeddings import E5Encoder,VectorCache
from ..lexicon import Lexicon
from ..lexicon.family_builder import FamilyLexicon
from ..matching import MatchEngine,MatchingPolicy
from ..matching.derivational import DerivationalMatcher
from ..matching.family import FamilyMatcher
from ..morphology import load_pipeline
from ..morphology.russian import RussianMorphology
from ..morphology.english import EnglishMorphology
from .compiler import compile_article,CompileOptions
from .publication import artifact_bytes, check_budget, write_exclusive, stage_outputs


def write_json(path: Path,value,*,compact=False):
    return write_exclusive(path,artifact_bytes(value,compact=compact))


def register(commands):
    fetch=commands.add_parser("fetch-article",help="snapshot Wikipedia paragraphs")
    fetch.add_argument("--lang",choices=["ru"],default="ru")
    source=fetch.add_mutually_exclusive_group(required=True)
    source.add_argument("--article")
    source.add_argument("--revision",type=int)
    fetch.add_argument("--user-agent",default=os.environ.get("CENSORLY_WIKI_USER_AGENT"))
    fetch.add_argument("--max-chars",type=int,default=12000)
    scope=fetch.add_mutually_exclusive_group()
    scope.add_argument("--full-article",dest="full_article",action="store_true",help="include article sections (default)")
    scope.add_argument("--lead-only",dest="full_article",action="store_false")
    fetch.set_defaults(full_article=True)
    fetch.add_argument("--max-words",type=int)
    fetch.add_argument("--output",type=Path,required=True)
    for name in ("compile","compile-batch"):
        cmd=commands.add_parser(name,help="compile private artifacts from local article snapshots")
        cmd.add_argument("--db",type=Path,required=True)
        cmd.add_argument("--schema",type=Path,required=True)
        cmd.add_argument("--matching-mode",choices=["derivation","family","semantic-legacy"],default="derivation")
        cmd.add_argument("--derivation-depth",type=int,choices=[1,2],default=None)
        cmd.add_argument("--policy",type=Path,help="legacy semantic mode only")
        cmd.add_argument("--e5-model",type=Path)
        cmd.add_argument("--cache",type=Path)
        cmd.add_argument("--slovorez-model",type=Path)
        cmd.add_argument("--answer-contrast",action="store_true")
        cmd.add_argument("--no-endings",action="store_true")
        cmd.add_argument("--min-body-tokens",type=int,default=20)
        cmd.add_argument("--max-tokens",type=int,default=5000)
        cmd.add_argument("--max-postings",type=int,default=1000000)
        cmd.add_argument("--target",choices=["generic","sites","go"],default="generic",
                         help="enforce runtime limits before publishing output")
        cmd.add_argument("--compact",action="store_true",help="omit JSON formatting whitespace")
        cmd.add_argument("--index-format",choices=["expanded","grouped"],default="expanded",
                         help="explicit v2 lossless grouped index; expanded v1 is default")
        cmd.add_argument("--input",type=Path,required=True)
        cmd.add_argument("--output",type=Path,required=True)


def execute(args):
    if args.command=="fetch-article":
        article=fetch_article(args.lang,title=args.article,revision_id=args.revision,
                             user_agent=args.user_agent,max_chars=args.max_chars,
                             full_article=args.full_article,max_words=args.max_words)
        result={"revision":article.revision_id,"sha256":write_json(args.output,asdict(article)),
                "characters":len(article.body)}
        print(json.dumps(result))
        return
    if args.matching_mode!="semantic-legacy" and (args.policy or args.e5_model or args.cache or args.answer_contrast):
        raise ValueError("semantic options require --matching-mode semantic-legacy")
    if args.matching_mode=="family" and args.derivation_depth is not None:
        raise ValueError("derivation depth is unavailable in family mode")
    if args.cache and (not args.e5_model or args.cache.resolve()==args.db.resolve()):
        raise ValueError("cache requires E5 and a separate DB")
    schema=json.loads(args.schema.read_text(encoding="utf-8"))
    if args.target=="sites" and args.max_postings>1_000_000:
        raise ValueError("Sites supports at most one million logical postings")
    if args.index_format=="grouped" and args.max_postings>1_000_000:
        raise ValueError("grouped format supports at most one million logical postings")
    options=CompileOptions(min_body_tokens=args.min_body_tokens,max_tokens=args.max_tokens,
                           max_postings=args.max_postings,answer_contrast=args.answer_contrast,
                           show_endings=not args.no_endings)
    if args.command=="compile":
        jobs=[(args.input,args.output)]
    else:
        manifest=json.loads(args.input.read_text(encoding="utf-8"))
        if not isinstance(manifest,list) or not 1<=len(manifest)<=365:
            raise ValueError("batch manifest must contain 1–365 snapshot paths")
        # Manifest paths are relative to the manifest; output names cannot escape.
        jobs=[(args.input.parent / path,args.output / (Path(path).stem+".puzzle.json")) for path in manifest]
        if len({out.resolve() for _,out in jobs})!=len(jobs):
            raise ValueError("duplicate batch output names")
    protected={args.db.resolve(),args.schema.resolve(),args.input.resolve(),
               *(p.resolve() for p,_ in jobs)}
    if args.cache:
        protected.add(args.cache.resolve())
    if args.policy:
        protected.add(args.policy.resolve())
    if any(out.resolve() in protected or out.exists() or out.is_symlink() for _,out in jobs):
        raise ValueError("output exists or overlaps an input")
    # Reject legacy-language snapshots before opening the DB or writing batch outputs.
    articles=[(Article.load(source),out) for source,out in jobs]
    if args.matching_mode!="semantic-legacy" and any(article.language!="ru" for article,_ in articles):
        raise ValueError("native compilation supports Russian articles only")
    with ExitStack() as stack:
        family_mode=args.matching_mode=="family"
        graph=None if family_mode else stack.enter_context(Lexicon(args.db))
        family_lexicon=stack.enter_context(FamilyLexicon(args.db)) if family_mode else None
        family_morphology=RussianMorphology() if family_mode else None
        family_matcher=FamilyMatcher(family_lexicon,family_morphology.known_surface_forms) if family_mode else None
        encoder=E5Encoder(args.e5_model) if args.e5_model else None
        cache=stack.enter_context(VectorCache(args.cache)) if args.cache else None
        resolver=ContextResolver(graph,encoder=encoder,cache=cache) if args.matching_mode=="semantic-legacy" else None
        policy=(MatchingPolicy.load(args.policy) if args.policy else MatchingPolicy()) if args.matching_mode=="semantic-legacy" else None
        pipelines={}
        adapters={}
        def forms(lang,lemma,pos):
            if lang not in adapters:
                adapters[lang]=RussianMorphology() if lang=="ru" else EnglishMorphology()
            return adapters[lang].forms(lemma,pos)
        engine=MatchEngine(graph,policy,forms) if args.matching_mode=="semantic-legacy" else None
        derivation_matcher=DerivationalMatcher(graph,forms,max_depth=args.derivation_depth or 1) if args.matching_mode=="derivation" else None
        results=[]
        staged=stack.enter_context(stage_outputs([out for _,out in articles]))
        for (article,out),stage in zip(articles,staged,strict=True):
            if family_matcher is not None:
                family_matcher.require_language(article.language)
            elif derivation_matcher is not None:
                derivation_matcher.require_language(article.language)
            elif not any(s["language"]==article.language for s in graph.stats()["sources"]):
                raise ValueError("lexical DB lacks article language")
            if article.language not in pipelines:
                pipelines[article.language]=load_pipeline(article.language)
            started=time.perf_counter()
            artifact=compile_article(article,graph,engine,resolver,schema,options=options,
                                     derivation_matcher=derivation_matcher,family_matcher=family_matcher,nlp=pipelines[article.language],
                                     slovorez_path=args.slovorez_model if article.language=="ru" else None,
                                     russian_morphology=family_morphology)
            compile_seconds=time.perf_counter()-started
            index=artifact["answerIndex"]
            if args.index_format=="grouped":
                artifact=factorize(artifact)
                validate_puzzle(artifact,schema)
            data=artifact_bytes(artifact,compact=args.compact)
            postings=sum(map(len,index.values()))
            check_budget(data,postings,args.target)
            compact_data=data if args.compact else artifact_bytes(artifact,compact=True)
            checksum=write_exclusive(stage,data)
            results.append({"output":str(out),"sha256":checksum,"tokens":len(artifact["tokens"]),
                            "target":args.target,"compileSeconds":compile_seconds,"artifactBytes":len(data),
                            "compactBytes":len(compact_data),"gzipBytes":len(gzip.compress(compact_data,mtime=0)),
                            "sections":len(artifact.get("sections",[])),"hints":len(artifact["hintEligibleTokenIds"]),
                            "maxPosting":max(map(len,index.values())),"schemaVersion":artifact["schemaVersion"],
                            "hidden":sum(not t["initiallyVisible"] for t in artifact["tokens"]),
                            "answers":len(index),
                            "postings":postings})
    print(json.dumps(results,ensure_ascii=False,indent=2))
