import sqlite3

import pytest

from censorly.lexicon.family_schema import SCHEMA
from censorly.lexicon.family_audit import UDER, MORPHY
from censorly.lexicon.family_siblings import SiblingIndex, compare_siblings
from censorly.matching.family import FamilyMatcher
from censorly.normalization import normalize


def fixture():
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    for source in (UDER,MORPHY):
        db.execute("INSERT INTO sources VALUES (?,?,?,?,?)",(source,"1","test","test","test"))
    def node(source,ident,lemma,pos,forms=()):
        db.execute("INSERT OR IGNORE INTO lexemes(lemma,normalized,pos) VALUES (?,?,?)",
                   (lemma,normalize(lemma),pos))
        lexeme=db.execute("SELECT id FROM lexemes WHERE lemma=? AND pos=?",(lemma,pos)).fetchone()[0]
        db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(ident,source,str(ident),lexeme))
        for word in (lemma,*forms):
            db.execute("INSERT OR IGNORE INTO surface_forms VALUES (?,?,?)",(normalize(word),lexeme,"known"))
    def edge(source,parent,child):
        db.execute("INSERT INTO native_edges VALUES (?,?,?,?)",(source,parent,child,"test:suffix"))
    for source,offset in ((UDER,0),(MORPHY,100)):
        for ident,lemma,pos,forms in [
            (1,"покупать","VERB",()),(2,"покупатель","NOUN",("покупателями",)),
            (3,"покупка","NOUN",("покупками",)),(4,"покупочный","ADJ",()),
            (5,"коса","NOUN",()),(6,"косарь","NOUN",()),(7,"косичка","NOUN",())
        ]:
            node(source,offset+ident,lemma,pos,forms)
        for a,b in [(1,2),(1,3),(3,4),(5,6)]:
            edge(source,offset+a,offset+b)
    # UDer has two source-native identities; MorphyNet collapses them.
    node(UDER,8,"коса","NOUN")
    edge(UDER,8,7)
    edge(MORPHY,105,107)
    # A second parent is not an output expansion.
    node(UDER,9,"предмет","NOUN")
    edge(UDER,9,3)
    node(UDER,10,"предметный","ADJ")
    edge(UDER,9,10)
    db.commit()
    return db


def test_exact_siblings_and_forms_are_not_transitive():
    with fixture() as db:
        index=SiblingIndex(db)
        projection=index.project("покупателями")
        for mode in projection:
            assert "покупками" in projection[mode]["surfaces"]
            assert "покупочный" not in projection[mode]["surfaces"]
            assert "предметный" not in projection[mode]["surfaces"]
        assert index.corroboration(1,2,3)==[101]
        assert index.topology()["collapsed_morphy_parents"]==1
        assert index.project("покупателями")==projection
        with pytest.raises(ValueError,match="budget"):
            index.witnesses("покупатель",max_witnesses=0)


def test_native_identity_guard_and_exact_corroboration():
    with fixture() as db:
        index=SiblingIndex(db)
        p=index.project("косарь")
        assert "косичка" in p["all_siblings"]["surfaces"]
        assert "косичка" not in p["guarded_siblings"]["surfaces"]
        assert "косичка" not in p["guarded_hybrid"]["surfaces"]
        assert "косичка" not in p["corroborated_siblings"]["surfaces"]
        assert index.corroboration(105,106,107)==[]


def test_projection_reports_recovered_and_new_false_positives():
    class EmptyLexicon:
        def family_surfaces(self, surface):
            return ()
    with fixture() as db:
        index=SiblingIndex(db)
        data={"sample":[
            {"id":"a","guess":"покупка","target":"покупатель","expected":True},
            {"id":"b","guess":"косичка","target":"косарь","expected":False},
            {"id":"c","guess":"покупатель","target":"покупка","expected":True},
        ]}
        report=compare_siblings(FamilyMatcher(EmptyLexicon()),index,data)
        all_=report["policies"]["all_siblings"]["datasets"]["sample"]
        guarded=report["policies"]["guarded_hybrid"]["datasets"]["sample"]
        assert all_["recovered_positive"]==2
        assert all_["new_false_positive"]==1
        assert guarded["recovered_positive"]==2
        assert guarded["new_false_positive"]==0
        assert guarded["changes"][0]["witnesses"]
        assert report["policies"]["baseline"]["datasets"]["sample"]["matcher"]["positive_hits"]==0
        assert report["scope"]=="shadow_projection"


def test_corroboration_does_not_merge_yo_or_distinct_parents():
    with fixture() as db:
        # The source-native split of коса above cannot be combined even
        # though the normalized lexical parent key is shared.
        index=SiblingIndex(db)
        assert not index.corroboration(105,106,107)
        assert index.nodes[5].key==index.nodes[8].key
        assert index.nodes[5].id!=index.nodes[8].id
