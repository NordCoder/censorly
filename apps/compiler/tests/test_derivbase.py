import gzip
from pathlib import Path

import pytest

from censorly.lexicon import Lexicon
from censorly.lexicon.derivbase import import_derivbase
from censorly.lexicon.store import connect,digest
from censorly.matching import MatchEngine,MatchTarget,MatchingPolicy

def row(ident,lemma,pos,parent="",rel=""):
    return "\t".join((ident,lemma+"#"+pos,lemma,pos,"","",parent,rel,"","{}"))

@pytest.fixture
def graph_path(tmp_path):
    path=tmp_path/"lex.sqlite"
    db=connect(path,create=True)
    with db:
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",("fixture","ru","1","synthetic","test","0","{}"))
        for lemma,pos in [("писатель","NOUN"),("писать","VERB"),("писательница","NOUN"),("лук","NOUN"),("луковица","NOUN"),("автор","NOUN")]:
            ident=db.execute("INSERT INTO lexemes(language,lemma,normalized,pos) VALUES ('ru',?,?,?)",(lemma,lemma,pos)).lastrowid
            for i in range(2 if lemma=="лук" else 1):
                syn="author" if lemma in {"писатель","автор"} else lemma+str(i)
                db.execute("INSERT INTO synsets VALUES (?,?,?,?,?,?) ON CONFLICT DO NOTHING",(syn,"fixture",syn,pos,"",""))
                sid=lemma+str(i)
                db.execute("INSERT INTO senses VALUES (?,?,?,?,?)",(sid,"fixture",sid,ident,syn))
    db.close()
    return path

def source(tmp_path,extra=""):
    path=tmp_path/"uder.tsv.gz"
    text="\n".join([
        row("1.0","писать","VERB"),
        row("1.1","писатель","NOUN","1.0","Type=Derivation&Rule=1"),
        row("1.2","писательница","NOUN","1.1","Type=Derivation"),
        row("2.0","лук","NOUN"),
        row("2.1","луковица","NOUN","2.0","Type=Derivation"),
        row("3.0","автор","NOUN"),
        row("3.1","писательница","NOUN","3.0","Type=Compound"),
    ])+"\n"+extra
    path.write_bytes(gzip.compress(text.encode()))
    return path

def test_direct_only_and_ambiguity(graph_path,tmp_path):
    path=source(tmp_path)
    report=import_derivbase(graph_path,path,expected_sha256=digest([path]))
    assert report["imported_edges"]==1 # duplicate lexical node blocks писательница
    assert report["skipped_non_derivation"]==1
    assert report["skipped_unlinked_or_ambiguous"]==2
    with Lexicon(graph_path) as graph:
        target=MatchTarget("ru","писатель","писатель","NOUN")
        # Isolate the opt-in UDer importer from the independent reviewed pairs.
        baseline=MatchingPolicy(reviewed_derivations=False,derivation_agreement=False)
        assert MatchEngine(graph,baseline).match("писать",target) is None
        assert MatchEngine(graph).match("писать",target).kind=="reviewed_derivation"
        engine=MatchEngine(graph,baseline,supplemental_derivations=True)
        assert engine.match("писать",target).source.startswith("uder-")
        assert engine.match("писать",MatchTarget("ru","автор","автор","NOUN")) is None
        assert engine.match("луковица",MatchTarget("ru","лук","лук","NOUN",sense_ids=("лук0",))) is None

def test_invalid_parent_rolls_back(graph_path,tmp_path):
    path=source(tmp_path,row("4.1","писатель","NOUN","missing","Type=Derivation")+"\n")
    with pytest.raises(ValueError,match="unresolved"):
        import_derivbase(graph_path,path,expected_sha256=digest([path]))
    with Lexicon(graph_path) as graph:
        assert graph.stats()["counts"]["sources"]==1
        assert graph.stats()["counts"]["lexeme_relations"]==0

def test_checksum(graph_path,tmp_path):
    with pytest.raises(ValueError,match="SHA-256"):
        import_derivbase(graph_path,source(tmp_path),expected_sha256="0"*64)
