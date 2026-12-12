"""CLI commands for building and inspecting local lexical data."""

import argparse
import json
from pathlib import Path

from .sources import SOURCES
from .store import Lexicon, import_source


def register(commands) -> None:
    lexicon = commands.add_parser("lexicon", help="offline lexical data")
    actions = lexicon.add_subparsers(dest="lexicon_action", required=True)
    actions.add_parser("sources", help="list supported sources")
    load = actions.add_parser("import", help="import one source transactionally")
    load.add_argument("--db", type=Path, required=True)
    load.add_argument("--source", choices=sorted(SOURCES), required=True)
    load.add_argument("--input", type=Path, required=True)
    load.add_argument("--sha256", help="expected source or bundle fingerprint")
    load.add_argument("--allow-dangling", action="store_true",
                      help="skip unresolved relations and record their counts")
    stats = actions.add_parser("stats")
    stats.add_argument("--db", type=Path, required=True)
    lookup = actions.add_parser("lookup")
    lookup.add_argument("--db", type=Path, required=True)
    lookup.add_argument("--lang", choices=["ru", "en"], required=True)
    lookup.add_argument("--pos")
    lookup.add_argument("word")


def execute(args: argparse.Namespace) -> None:
    if args.lexicon_action == "sources":
        from dataclasses import asdict
        result = [asdict(source) for source in SOURCES.values()]
    elif args.lexicon_action == "import":
        result = import_source(args.db, args.source, args.input,
                               expected_sha256=args.sha256, allow_dangling=args.allow_dangling)
    else:
        with Lexicon(args.db) as db:
            if args.lexicon_action == "stats":
                result = db.stats()
            else:
                result = db.lookup(args.lang, args.word, args.pos)
                for sense in result:
                    sense["members"] = db.members(sense["synset_id"])
                    sense["synset_relations"] = db.relations("synset", sense["synset_id"])
                    sense["sense_relations"] = db.relations("sense", sense["sense_id"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
