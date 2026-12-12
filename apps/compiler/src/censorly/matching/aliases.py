"""Import curated entity aliases, without automatic entity linking."""

from contextlib import closing
import hashlib
import json
from pathlib import Path
import re

from ..lexicon.store import connect
from ..normalization import normalize


def import_aliases(db_path: Path, path: Path) -> dict:
    data = path.read_bytes()
    doc = json.loads(data)
    if not isinstance(doc, dict) or set(doc) != {"source", "entities"}:
        raise ValueError("invalid aliases document")
    source = doc["source"]
    required = {"id", "language", "version", "license", "url"}
    if (set(source) != required or source["language"] not in {"ru", "en"}
            or any(not isinstance(value, str) or not value.strip() for value in source.values())):
        raise ValueError("invalid alias source")
    sha = hashlib.sha256(data).hexdigest()
    rows = []
    entities = set()
    for entry in doc["entities"]:
        if set(entry) != {"id", "aliases"} or not re.fullmatch(r"Q[1-9][0-9]*", entry["id"]):
            raise ValueError("invalid Wikidata entity ID")
        if entry["id"] in entities or not isinstance(entry["aliases"], list) or not entry["aliases"]:
            raise ValueError("duplicate or empty entity")
        entities.add(entry["id"])
        for alias in entry["aliases"]:
            if not isinstance(alias, str) or not normalize(alias):
                raise ValueError("empty alias")
            rows.append((entry["id"], source["id"], source["language"], alias, normalize(alias)))
    if not rows or len(set(rows)) != len(rows):
        raise ValueError("empty or duplicate aliases")
    report = {"source": source["id"], "sha256": sha, "entities": len(entities), "aliases": len(rows)}
    with closing(connect(db_path, create=True)) as db, db:
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)", (
            source["id"], source["language"], source["version"], source["license"], source["url"],
            sha, json.dumps(report),
        ))
        db.executemany("INSERT INTO entities VALUES (?) ON CONFLICT DO NOTHING",
                       ((ident,) for ident in sorted(entities)))
        db.executemany("INSERT INTO entity_aliases VALUES (?,?,?,?,?)", rows)
    return report
