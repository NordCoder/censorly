"""Materialized family lexicon commands."""
import json
from pathlib import Path
from .family_builder import build_family_db, FamilyLexicon


def register(commands):
    build = commands.add_parser("build-family-lexicon",help="build offline v4 family snapshot")
    build.add_argument("--db",type=Path,required=True,help="native derivation graph")
    build.add_argument("--output",type=Path,required=True,help="separate family SQLite snapshot")
    lookup = commands.add_parser("family-lookup",help="inspect precomputed family IDs")
    lookup.add_argument("--db",type=Path,required=True)
    lookup.add_argument("surface")


def execute(args):
    if args.command=="build-family-lexicon":
        result = build_family_db(args.db,args.output)
    else:
        with FamilyLexicon(args.db) as lexicon:
            result = {"surface":args.surface,"families":lexicon.families(args.surface),
                      "fingerprint":lexicon.metadata["fingerprint"]}
    print(json.dumps(result,ensure_ascii=False,indent=2))
