"""Diagnostic commands. Compilation calls the same matching engine."""

from dataclasses import asdict
import json
from pathlib import Path

from ..lexicon import Lexicon
from ..morphology.english import EnglishMorphology
from ..morphology.russian import RussianMorphology
from .aliases import import_aliases
from .engine import MatchEngine, MatchTarget
from .policy import MatchingPolicy


def register(commands) -> None:
    for name in ("match", "candidates"):
        parser = commands.add_parser(name, help="inspect admissible answers for a target lemma")
        parser.add_argument("--db", type=Path, required=True)
        parser.add_argument("--lang", choices=["ru", "en"], required=True)
        parser.add_argument("--pos", required=True)
        parser.add_argument("--lemma", help="target lemma if different from target surface")
        parser.add_argument("--sense", action="append", default=None)
        parser.add_argument("--uncertain", action="store_true", help="no selected sense; reviewed and unanimous derivations remain available")
        parser.add_argument("--entity")
        parser.add_argument("--policy", type=Path)
        parser.add_argument("--with-forms", action="store_true", help="use installed morphology packages")
        if name == "match":
            parser.add_argument("guess")
        parser.add_argument("target")
    aliases = commands.add_parser("aliases-import", help="import curated entity aliases")
    aliases.add_argument("--db", type=Path, required=True)
    aliases.add_argument("--input", type=Path, required=True)


def execute(args) -> None:
    if args.command == "aliases-import":
        print(json.dumps(import_aliases(args.db, args.input), ensure_ascii=False, indent=2))
        return
    if args.uncertain and args.sense:
        raise ValueError("--uncertain and --sense are mutually exclusive")
    lemma = args.lemma or args.target
    policy = MatchingPolicy.load(args.policy) if args.policy else MatchingPolicy()
    provider = None
    forms = ()
    if args.with_forms:
        adapter = RussianMorphology() if args.lang == "ru" else EnglishMorphology()
        provider = lambda lang, word, pos: adapter.forms(word, pos) if lang == args.lang else ()
        forms = adapter.forms(lemma, args.pos)
    target = MatchTarget(args.lang, args.target, lemma, args.pos, forms,
                         () if args.uncertain else tuple(args.sense) if args.sense else None,
                         args.entity)
    with Lexicon(args.db) as graph:
        engine = MatchEngine(graph, policy, provider)
        if args.command == "match":
            evidence = engine.match(args.guess, target)
            result = {"match": evidence is not None, "evidence": asdict(evidence) if evidence else None}
        else:
            result = {k: asdict(v) for k, v in engine.candidates(target).items()}
    print(json.dumps(result, ensure_ascii=False, indent=2))
