import gzip
import json
from pathlib import Path

import pytest

from censorly.lexicon import Lexicon, import_source
from censorly.lexicon.store import connect,digest
from censorly.lexicon.wiktionary import import_wiktionary
from censorly.matching import MatchEngine,MatchTarget

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/lexicon/oewn-synthetic.xml"

@pytest.fixture
def graph_path(tmp_path):
    path=tmp_path/"lex.sqlite"
    import_source(path,"oewn-2024",EN)
    db=connect(path,create=True)
    with db:
        for lemma in ("canine","pup"):
            syn="test-"+lemma
            db.execute("INSERT INTO synsets VALUES (?,?,?,?,?,?)",(syn,"oewn-2024",syn,"NOUN","","test"))
            ident=db.execute("INSERT INTO lexemes(language,lemma,normalized,pos) VALUES ('en',?,?,'NOUN')",(lemma,lemma)).lastrowid
            db.execute("INSERT INTO senses VALUES (?,?,?,?,?)",(syn,"oewn-2024",syn,ident,syn))
    db.close()
    return path

def entry(word,*synonyms,**extra):
    return {"word":word,"lang_code":"en","pos":"noun",
            "senses":[{"glosses":["synthetic"],"synonyms":[{"word":w} for w in synonyms]}],**extra}

def write(tmp_path,rows):
    path=tmp_path/"wiki.jsonl.gz"
    path.write_bytes(gzip.compress(("\n".join(json.dumps(r) for r in rows)+"\n").encode()))
    return path

def import_test(db,path):
    return import_wiktionary(db,path,"en",version="fixture",expected_sha256=digest([path]),edition="en")

def test_reciprocal_opt_in(graph_path,tmp_path):
    path=write(tmp_path,[entry("dog","canine","pup","animal","bow"),entry("canine","dog"),
                         entry("pup"),entry("animal","dog"),entry("bow","dog")])
    report=import_test(graph_path,path)
    assert report["imported_edges"]==2 # dog/canine + conflicting hypernym dog/animal
    with Lexicon(graph_path) as graph:
        target=MatchTarget("en","dog","dog","NOUN")
        assert MatchEngine(graph).match("canine",target) is None
        engine=MatchEngine(graph,supplemental_synonyms=True)
        assert engine.match("canine",target).source.startswith("wiktionary-")
        assert engine.match("pup",target) is None
        assert engine.match("bow",target) is None
        assert engine.match("animal",target) is None # typed hypernym wins
        assert engine.match("dog",MatchTarget("en","canine","canine","NOUN"))

def test_ambiguous_or_qualified_not_imported(graph_path,tmp_path):
    a=entry("dog","canine")
    b=entry("canine","dog")
    b["senses"][0]["synonyms"][0]["tags"]=["archaic"]
    path=write(tmp_path,[a,b,entry("dog","canine")])
    assert import_test(graph_path,path)["imported_edges"]==0

def test_checksum_and_empty_language(graph_path,tmp_path):
    path=write(tmp_path,[entry("dog","canine")])
    with pytest.raises(ValueError,match="SHA-256"):
        import_wiktionary(graph_path,path,"en",version="fixture",expected_sha256="0"*64,edition="en")
    with pytest.raises(ValueError,match="no entries"):
        import_wiktionary(graph_path,path,"ru",version="fixture",expected_sha256=digest([path]),edition="en")
