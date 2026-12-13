"""Offline compiler entry point."""

import argparse
import json
from pathlib import Path
import sqlite3
import xml.etree.ElementTree as ET

from jsonschema import ValidationError

from . import __version__
from .lexicon import commands as lexical_commands
from .lexicon import wordformation_commands, family_commands
from .morphology import commands as morphology_commands
from .matching import commands as matching_commands
from .disambiguation import commands as context_commands
from .quality import commands as quality_commands
from .compilation import commands as compilation_commands
from .validation import validate_puzzle


def main() -> int:
    parser = argparse.ArgumentParser(prog="censorly")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a private puzzle artifact")
    validate.add_argument("artifact", type=Path)
    validate.add_argument("--schema", type=Path, required=True)
    lexical_commands.register(commands)
    wordformation_commands.register(commands)
    family_commands.register(commands)
    morphology_commands.register(commands)
    matching_commands.register(commands)
    context_commands.register(commands)
    quality_commands.register(commands)
    compilation_commands.register(commands)
    args = parser.parse_args()
    try:
        if args.command == "lexicon":
            lexical_commands.execute(args)
        elif args.command in {"import-wordformation","wordformation-candidates","wordformation-benchmark"}:
            wordformation_commands.execute(args)
        elif args.command in {"build-family-lexicon", "family-lookup"}:
            family_commands.execute(args)
        elif args.command in {"analyze", "forms"}:
            morphology_commands.execute(args)
        elif args.command in {"match", "candidates", "aliases-import"}:
            matching_commands.execute(args)
        elif args.command in {"resolve", "precompute-embeddings"}:
            context_commands.execute(args)
        elif args.command in {"benchmark", "import-ruwordnet-db", "import-derivbase", "import-wiktionary"}:
            quality_commands.execute(args)
        elif args.command in {"fetch-article","compile","compile-batch"}:
            compilation_commands.execute(args)
        else:
            artifact = json.loads(args.artifact.read_text(encoding="utf-8"))
            schema = json.loads(args.schema.read_text(encoding="utf-8"))
            validate_puzzle(artifact, schema)
            print("valid puzzle artifact")
    except (OSError, ValueError, ValidationError, sqlite3.Error, ET.ParseError, KeyError, ImportError) as exc:
        parser.exit(1, f"error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
