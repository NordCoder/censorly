"""Context diagnostics and optional batched precomputation."""

from contextlib import ExitStack
from dataclasses import asdict
import json
from pathlib import Path

from ..lexicon import Lexicon
from ..morphology import analyze_document
from .embeddings import E5Encoder, VectorCache
from .profiles import Profiles
from .resolver import ContextResolver, ResolverPolicy, resolve_document


def register(commands) -> None:
    resolve = commands.add_parser("resolve", help="resolve senses in a local document")
    resolve.add_argument("--db", type=Path, required=True)
    resolve.add_argument("--lang", choices=["ru","en"], required=True)
    source = resolve.add_mutually_exclusive_group(required=True)
    source.add_argument("--text")
    source.add_argument("--file", type=Path)
    resolve.add_argument("--token-id", type=int)
    resolve.add_argument("--e5-model", type=Path)
    resolve.add_argument("--cache", type=Path)
    resolve.add_argument("--e5-min-score", type=float, default=0.80)
    resolve.add_argument("--e5-min-margin", type=float, default=0.035)
    precompute = commands.add_parser("precompute-embeddings", help="cache lexical synset profiles")
    precompute.add_argument("--db", type=Path, required=True)
    precompute.add_argument("--lang", choices=["ru","en"], required=True)
    precompute.add_argument("--e5-model", type=Path, required=True)
    precompute.add_argument("--cache", type=Path, required=True)
    precompute.add_argument("--limit", type=int, help="cap number of profiles for a smoke run")


def execute(args) -> None:
    if args.cache and args.cache.resolve() == args.db.resolve():
        raise ValueError("embedding cache must be separate from the lexical DB")
    with ExitStack() as stack:
        graph = stack.enter_context(Lexicon(args.db))
        encoder = E5Encoder(args.e5_model) if args.e5_model else None
        cache = stack.enter_context(VectorCache(args.cache)) if args.cache else None
        if args.command == "resolve":
            policy = ResolverPolicy(e5_min_score=args.e5_min_score, e5_min_margin=args.e5_min_margin)
            resolver = ContextResolver(graph, policy=policy, encoder=encoder, cache=cache)
            text = args.text if args.text is not None else args.file.read_text(encoding="utf-8")
            output = resolve_document(analyze_document(text, args.lang), resolver)
            if args.token_id is not None:
                output = tuple(t for t in output if t.token_id == args.token_id)
                if not output:
                    raise ValueError("token ID is not a hidden supported-language token")
            result = [asdict(t) for t in output]
        else:
            if args.limit is not None and args.limit < 1:
                raise ValueError("limit must be positive")
            profiles = Profiles(graph)
            cursor = graph.db.execute("""
                SELECT y.id FROM synsets y JOIN sources s ON s.id=y.source_id
                WHERE s.language=? ORDER BY y.id LIMIT ?
            """, (args.lang, args.limit if args.limit is not None else -1))
            count = 0
            while rows := cursor.fetchmany(32):
                cache.passages(encoder, [profiles.get(row[0]).passage() for row in rows])
                count += len(rows)
            result = {"profiles": count, "model": encoder.fingerprint, "language": args.lang}
    print(json.dumps(result, ensure_ascii=False, indent=2))
