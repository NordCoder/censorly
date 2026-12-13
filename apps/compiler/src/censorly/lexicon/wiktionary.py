"""Conservative supplemental synonym import from Wiktextract JSONL.

Only reciprocal explicitly labelled synonyms with unambiguous endpoints.
Never create a semantic sense or infer equivalence from similar glosses.
"""

from collections import Counter, defaultdict
from contextlib import closing
import gzip
import json
from pathlib import Path
import re

from ..normalization import normalize
from .store import connect, digest

POS = {"noun":"NOUN","verb":"VERB","adj":"ADJ","adv":"ADV"}
SOURCE_URL = "https://kaikki.org/"
LICENSE = "CC-BY-SA / GFDL (Wiktionary; preserve snapshot attribution)"


def word_key(word, pos):
    if not isinstance(word,str) or not word.strip() or not all(
        c.isalpha() or c in " -" for c in word
    ):
        return None
    return (normalize(word),pos)


def synonym_words(links):
    for link in links:
        # Qualified or explicitly sense-labelled links are not safe to map
        # without an independent alignment between source senses.
        if not isinstance(link,dict) or any(link.get(k) for k in (
            "tags","raw_tags","sense","topics","alt","qualifier","note","uncertain"
        )):
            continue
        yield link.get("word")


def import_wiktionary(db_path: Path, path: Path, language: str, *,
                      version: str, expected_sha256: str, edition: str):
    if language not in {"ru","en"} or edition not in {"ru","en"}:
        raise ValueError("unsupported Wiktionary language or edition")
    if not version or not re.fullmatch(r"[a-zA-Z0-9._-]{1,64}",version):
        raise ValueError("invalid snapshot version")
    if not re.fullmatch(r"[0-9a-fA-F]{64}",expected_sha256):
        raise ValueError("expected SHA-256 is required")
    if not db_path.is_file() or db_path.resolve() == path.resolve():
        raise ValueError("existing lexical DB and separate Wiktionary input required")
    sha = digest([path])
    if sha != expected_sha256.lower():
        raise ValueError("Wiktionary SHA-256 mismatch")
    source = f"wiktionary-{edition}-{language}-{version}"
    counts = Counter()
    seen = Counter()
    outgoing = defaultdict(set)
    with closing(connect(db_path)) as db:
        candidates = defaultdict(list)
        for row in db.execute("""
            SELECT l.id,l.normalized,l.pos,count(s.id) AS sense_count
            FROM lexemes l LEFT JOIN senses s ON s.lexeme_id=l.id
            WHERE l.language=? GROUP BY l.id
        """,(language,)):
            candidates[(row["normalized"],row["pos"])].append((row["id"],row["sense_count"]))
    eligible = {k:v[0][0] for k,v in candidates.items() if len(v)==1 and v[0][1]==1}
    opener = gzip.open if path.suffix==".gz" else open
    with opener(path,"rt",encoding="utf-8-sig") as stream:
        for i,line in enumerate(stream,1):
            if not line.strip():
                continue
            entry = json.loads(line)
            if not isinstance(entry,dict):
                raise ValueError(f"invalid Wiktextract entry at line {i}")
            if entry.get("lang_code") != language:
                continue
            counts["language_entries"] += 1
            key = word_key(entry.get("word"),POS.get(entry.get("pos")))
            if key not in eligible:
                continue
            seen[key] += 1
            senses = entry.get("senses",[])
            if len(senses)!=1 or not isinstance(senses[0],dict):
                counts["ambiguous_entries"] += 1
                continue
            sense = senses[0]
            if (not sense.get("glosses") or sense.get("form_of") or sense.get("alt_of")
                    or set(sense.get("tags",[])) & {"form-of","alt-of","no-gloss","obsolete","archaic"}):
                counts["non_lexical_entries"] += 1
                continue
            for word in synonym_words(sense.get("synonyms",[])+entry.get("synonyms",[])):
                other = word_key(word,key[1])
                if other in eligible and other != key:
                    outgoing[key].add(other)
    if digest([path]) != sha:
        raise ValueError("Wiktionary input changed during import")
    if not counts["language_entries"]:
        raise ValueError("no entries in requested language")
    # Duplicated headwords (including etymologies) are ambiguous.
    rows = []
    for key,others in sorted(outgoing.items()):
        if seen[key]!=1:
            continue
        for other in sorted(others):
            if key>=other or seen[other]!=1 or key not in outgoing.get(other,set()):
                continue
            rows.append((source,eligible[key],eligible[other],"synonym_candidate","reciprocal_synonym"))
    with closing(connect(db_path,create=True)) as db, db:
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",(
            source,language,version,LICENSE,f"https://{edition}.wiktionary.org/ (extracted via {SOURCE_URL})",sha,"{}"))
        db.executemany("INSERT INTO lexeme_relations VALUES (?,?,?,?,?)",rows)
        report = {"source":source,"sha256":sha,"eligible_lexemes":len(eligible),
                  "imported_edges":len(rows),**dict(counts)}
        db.execute("UPDATE sources SET report=? WHERE id=?",(json.dumps(report),source))
    return report
