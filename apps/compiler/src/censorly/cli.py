"""Offline compiler entry point."""

import argparse
import json
from pathlib import Path

from jsonschema import ValidationError

from . import __version__
from .validation import validate_puzzle


def main() -> int:
    parser = argparse.ArgumentParser(prog="censorly")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    validate = commands.add_parser("validate", help="validate a private puzzle artifact")
    validate.add_argument("artifact", type=Path)
    validate.add_argument("--schema", type=Path, required=True)
    args = parser.parse_args()
    try:
        artifact = json.loads(args.artifact.read_text(encoding="utf-8"))
        schema = json.loads(args.schema.read_text(encoding="utf-8"))
        validate_puzzle(artifact, schema)
    except (OSError, ValueError, ValidationError) as exc:
        parser.exit(1, f"invalid artifact: {exc}\n")
    print("valid puzzle artifact")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
