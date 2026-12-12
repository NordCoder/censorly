"""CLI for inspecting private intermediate morphology."""

from dataclasses import asdict
import json
from pathlib import Path

from .english import EnglishMorphology
from .pipeline import analyze_document
from .russian import RussianMorphology
from .visibility import DEFAULT_VISIBLE_POS, VisibilityPolicy


def register(commands) -> None:
    analyze = commands.add_parser("analyze", help="analyze and mask local text")
    analyze.add_argument("--lang", choices=["ru", "en"], required=True)
    source = analyze.add_mutually_exclusive_group(required=True)
    source.add_argument("--text")
    source.add_argument("--file", type=Path)
    analyze.add_argument("--no-endings", action="store_true")
    analyze.add_argument("--no-postfixes", action="store_true")
    analyze.add_argument("--visible-pos", nargs="*", default=sorted(DEFAULT_VISIBLE_POS))
    analyze.add_argument("--slovorez-model", type=Path)
    analyze.add_argument("--masked-only", action="store_true")
    forms = commands.add_parser("forms", help="generate normalized forms of a lemma")
    forms.add_argument("--lang", choices=["ru", "en"], required=True)
    forms.add_argument("--pos", required=True)
    forms.add_argument("lemma")


def execute(args) -> None:
    if args.command == "forms":
        adapter = RussianMorphology() if args.lang == "ru" else EnglishMorphology()
        print(json.dumps(adapter.forms(args.lemma, args.pos), ensure_ascii=False))
        return
    text = args.text if args.text is not None else args.file.read_text(encoding="utf-8")
    policy = VisibilityPolicy(frozenset(args.visible_pos), not args.no_endings, not args.no_postfixes)
    doc = analyze_document(text, args.lang, policy=policy, slovorez_path=args.slovorez_model)
    if args.masked_only:
        print(doc.masked())
    else:
        print(json.dumps(asdict(doc) | {"masked": doc.masked()}, ensure_ascii=False, indent=2))
