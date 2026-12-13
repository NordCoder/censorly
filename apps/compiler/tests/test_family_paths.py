import sqlite3
import pytest

from censorly.lexicon.family_paths import TypedPathIndex, aspect_pairs, prefix_rule
from censorly.lexicon.family_audit import UDER, MORPHY, ASPECT
from censorly.lexicon.family_schema import SCHEMA
from censorly.normalization import normalize


def fixture():
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO sources VALUES (?,?,?,?,?)",(UDER,"1","test","test","test"))
    def node(i,w,p):
        db.execute("INSERT INTO lexemes VALUES (?,?,?,?)",(i,w,normalize(w),p))
        db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(i,UDER,str(i),i))
        db.execute("INSERT INTO surface_forms VALUES (?,?,?)",(normalize(w),i,"lemma"))
    for i,w,p in [
        (1,"работа","NOUN"),(2,"работный","ADJ"),(3,"безработный","ADJ"),
        (4,"безработица","NOUN"),(5,"работник","NOUN"),
        (6,"читать","VERB"),(7,"чтить","VERB"),(8,"читатель","NOUN"),
        (9,"чтение","NOUN"),(10,"начинать","VERB"),(11,"начать","VERB"),
        (12,"начинание","NOUN"),(13,"начало","NOUN"),(14,"начальный","ADJ"),
        (15,"начальник","NOUN"),(16,"строить","VERB"),(17,"перестроить","VERB"),
        (18,"строительство","NOUN"),(19,"перестройка","NOUN")
    ]:
        node(i,w,p)
    for a,b,k in [(1,2,"SFX"),(2,3,"PFX"),(3,4,"SFX"),(1,5,"SFX"),
                  (7,6,"SFX"),(6,8,"SFX"),(7,9,"SFX"),
                  (10,12,"SFX"),(11,13,"SFX"),(11,14,"SFX"),(14,15,"SFX"),
                  (16,17,"PFX"),(16,18,"SFX"),(17,19,"SFX")]:
        db.execute("INSERT INTO native_edges VALUES (?,?,?,?)",(UDER,a,b,"Process="+k+"&Type=Derivation"))
    db.commit()
    return db


def test_prefix_chain_and_fork_are_exact_symmetric_and_nontransitive():
    with fixture() as db:
        idx=TypedPathIndex(db,[("начинать","начать")],{"id":ASPECT})
        for a,b,mode in [("работа","безработица","prefix_chain"),
                         ("строительство","перестройка","prefix_fork"),
                         ("читатель","чтение","verb_bridge")]:
            assert b in idx.project(a)[mode]["surfaces"]
            assert a in idx.project(b)[mode]["surfaces"]
        assert "работник" not in idx.project("безработица")["typed_union"]["surfaces"]
        assert "чтение" not in idx.project("читатель")["prefix_fork"]["surfaces"]
        assert prefix_rule(MORPHY,"prefix:без")
        assert not prefix_rule(UDER,"Process=SFX&Rule=1")
        with pytest.raises(ValueError,match="budget"):
            idx.witnesses("работа",max_visits=0)


def test_aspect_links_are_one_hop_and_have_typed_provenance():
    with fixture() as db:
        idx=TypedPathIndex(db,[("начинать","начать")],{"id":ASPECT})
        assert "начать" in idx.project("начинать")["aspect_direct"]["surfaces"]
        assert "начинать" in idx.project("начать")["aspect_direct"]["surfaces"]
        assert "начало" in idx.project("начинание")["aspect_derivatives"]["surfaces"]
        assert "начинание" in idx.project("начало")["aspect_derivatives"]["surfaces"]
        assert "начальник" not in idx.project("начинать")["typed_union"]["surfaces"]
        witness=idx.project("начинание")["aspect_derivatives"]["nodes"][13][0]
        assert idx.describe(witness)["edges"][1]["evidence_source"]==ASPECT
        assert idx.topology()["aspect"]["aligned_source_pairs"]==1


def test_aspect_import_rejects_conflicting_partner_and_wrong_type():
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript("""
      CREATE TABLE sources(id,version,license,url,sha256);
      CREATE TABLE derivation_nodes(source_id,node_id,lemma,normalized,pos);
      CREATE TABLE derivation_edges(source_id,parent_id,child_id,raw_kind);
    """)
    db.execute("INSERT INTO sources VALUES (?,?,?,?,?)",(ASPECT,"1","test","test","hash"))
    db.executemany("INSERT INTO derivation_nodes VALUES (?,?,?,?,?)",
                   [(ASPECT,x,x,x,"VERB") for x in ("начинать","начать","кончать")])
    db.execute("INSERT INTO derivation_edges VALUES (?,?,?,?)",(ASPECT,"начинать","начать","aspect:reciprocal"))
    pairs,meta=aspect_pairs(db)
    assert pairs==[("начать","начинать")]
    assert meta["id"]==ASPECT
    db.execute("INSERT INTO derivation_edges VALUES (?,?,?,?)",(ASPECT,"начинать","кончать","aspect:reciprocal"))
    with pytest.raises(ValueError,match="ambiguous"):
        aspect_pairs(db)
    db.close()


def test_aspect_does_not_align_ambiguous_native_verb():
    with fixture() as db:
        db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(20,UDER,"20",10))
        idx=TypedPathIndex(db,[("начинать","начать")],{"id":ASPECT})
        assert not idx.project("начинать")["aspect_direct"]["surfaces"]
