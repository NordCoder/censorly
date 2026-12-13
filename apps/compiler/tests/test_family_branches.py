import gzip
import json
import sqlite3

from censorly.lexicon.family_branches import BranchAudit, BranchEvidence, compare_branches
from censorly.lexicon.wiktionary_evidence import build_evidence, EvidenceStore, sha256_file, SOURCE_URL
from censorly.lexicon.family_schema import SCHEMA
from censorly.lexicon.family_audit import UDER
from censorly.matching.family import FamilyMatcher


def fixture(tmp_path,*,alternate=False,direct=False,unassigned=False):
    source=tmp_path/"wiki.jsonl.gz"
    words=[
        {"word":"коса","pos":"noun","related":[{"word":"косарь"}]},
        {"word":"коса","pos":"noun","related":[] if unassigned else [{"word":"косичка"}]},
        {"word":"косарь","pos":"noun","related":[{"word":"косичка"}] if direct else []},
        {"word":"косичка","pos":"noun"},
        {"word":"коса","pos":"noun","senses":[{"form_of":[{"word":"косой"}]}],
         "related":[{"word":"косарь"},{"word":"косичка"}]},
    ]
    with gzip.open(source,"wt",encoding="utf-8") as stream:
        for record in words:
            stream.write(json.dumps({"lang_code":"ru",**record},ensure_ascii=False)+"\n")
    path=tmp_path/"wiki.sqlite"
    build_evidence(source,path,{"edition":"ruwiktionary","url":SOURCE_URL,"lineage":"ruwiktionary",
        "scope":"sample","approval":"research-only","version":"fixture","sha256":sha256_file(source)})
    db=sqlite3.connect(":memory:")
    db.row_factory=sqlite3.Row
    db.executescript(SCHEMA)
    db.execute("INSERT INTO sources VALUES (?,?,?,?,?)",(UDER,"1","test","test","test"))
    for i,word in [(1,"коса"),(2,"косарь"),(3,"косичка")]:
        db.execute("INSERT INTO lexemes VALUES (?,?,?,?)",(i,word,word,"NOUN"))
        db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(i,UDER,str(i),i))
        db.execute("INSERT INTO surface_forms VALUES (?,?,?)",(word,i,"lemma"))
    for a,b in [(1,2),(1,3)]+([(2,3)] if alternate else []):
        db.execute("INSERT INTO native_edges VALUES (?,?,?,?)",(UDER,a,b,"test"))
    db.execute("INSERT INTO families VALUES (?,?,?,?,?)",(1,"family",UDER,"base",3))
    db.executemany("INSERT INTO family_members VALUES (?,?)",[(1,i) for i in (1,2,3)])
    class Lexicon:
        def family_surfaces(self,word):
            return ("коса","косарь","косичка")
    lex=Lexicon()
    lex.db=db
    return lex,path


def test_cut_requires_positive_disjoint_assignments(tmp_path):
    lex,path=fixture(tmp_path)
    with EvidenceStore(path) as evidence:
        audit=BranchAudit(lex,BranchEvidence(evidence))
        result=audit.assess("косарь","косичка")
        assert result["branch_cut"]
        assert result["branch_cut_with_direct_rescue"]
        assert audit.assess("косичка","косарь")["branch_cut"]
        assert not audit.assess("коса","косарь")["branch_cut"]
        assert not audit.assess("коса","коса")["branch_cut"]
    lex.db.close()


def test_alternate_native_path_prevents_cut(tmp_path):
    lex,path=fixture(tmp_path,alternate=True)
    with EvidenceStore(path) as evidence:
        assert not BranchAudit(lex,BranchEvidence(evidence)).assess("косарь","косичка")["branch_cut"]
    lex.db.close()


def test_missing_assignment_is_not_conflict(tmp_path):
    lex,path=fixture(tmp_path,unassigned=True)
    with EvidenceStore(path) as evidence:
        assert not BranchAudit(lex,BranchEvidence(evidence)).assess("косарь","косичка")["branch_cut"]
    lex.db.close()


def test_direct_counterevidence_rescues_pair(tmp_path):
    lex,path=fixture(tmp_path,direct=True)
    with EvidenceStore(path) as evidence:
        result=BranchAudit(lex,BranchEvidence(evidence)).assess("косарь","косичка")
        assert result["branch_cut"]
        assert not result["branch_cut_with_direct_rescue"]
    lex.db.close()


def test_independent_inflection_is_preserved_and_alternate_family_blocks_veto(tmp_path):
    lex,path=fixture(tmp_path)
    data={"sample":[{"id":"a","guess":"косарь","target":"косичка","expected":False}]}
    with EvidenceStore(path) as evidence:
        forms=lambda word:("косарь",)
        result=compare_branches(FamilyMatcher(lex,forms),lex,evidence,forms,data)
        assert result["policies"]["branch_cut"]["datasets"]["sample"]["removed_false_positive"]==0
        lex.db.execute("INSERT INTO families VALUES (?,?,?,?,?)",(2,"overlay",UDER,"overlay",2))
        lex.db.executemany("INSERT INTO family_members VALUES (?,?)",[(2,2),(2,3)])
        assert not BranchAudit(lex,BranchEvidence(evidence)).assess("косарь","косичка")["branch_cut"]
    lex.db.close()
