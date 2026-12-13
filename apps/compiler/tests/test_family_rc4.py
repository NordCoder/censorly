import gzip
import json
import sqlite3

import pytest

from censorly.lexicon.family_rc4 import ResearchBuilder, MaterializedRC4, SCHEMA as RC4_SCHEMA, APPLICATION_ID, VERSION, POLICY
from censorly.lexicon.wiktionary_evidence import EvidenceStore, build_evidence, sha256_file, SOURCE_URL
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.lexicon.family_audit import ASPECT
from censorly.matching.family import FamilyMatcher
from censorly.matching import MatchTarget
from test_family_branches import fixture as branch_fixture
from test_family_siblings import fixture as sibling_fixture


def seal(db,path):
    db.execute(f"PRAGMA application_id={APPLICATION_ID}")
    db.execute(f"PRAGMA user_version={VERSION}")
    db.executemany("INSERT INTO metadata VALUES (?,?)",
                   [(k,json.dumps(v)) for k,v in {"policy":POLICY,"research_only":True,
                                                  "fingerprint":"test","sources":[]}.items()])
    db.commit()
    with sqlite3.connect(path) as out:
        db.backup(out)


def test_cut_materialized_without_blocking_ambiguous_spokes(tmp_path):
    lex,path=branch_fixture(tmp_path)
    with EvidenceStore(path) as store:
        builder=ResearchBuilder(lex,store,[],{"id":ASPECT})
        cuts=list(builder.vetoes())
        assert len(cuts)==1 and cuts[0][:3]==(1,2,3)
        assert not list(builder.additions())
        lex.db.executescript(RC4_SCHEMA)
        lex.db.executemany("INSERT INTO rc4_veto VALUES (?,?,?,?)",cuts)
        candidate=tmp_path/"candidate.sqlite"
        seal(lex.db,candidate)
    with MaterializedRC4(candidate) as db:
        assert set(db.family_surfaces("коса"))=={"коса","косарь","косичка"}
        assert "косичка" not in db.family_surfaces("косарь")
        assert "косарь" not in db.family_surfaces("косичка")
        match=FamilyMatcher(db,lambda word:("косарь",) if word=="косичка" else ())
        assert match.match("косарь",MatchTarget("ru","косичка","","X")).kind=="inflection"
    with pytest.raises(ValueError):
        FamilyLexicon(candidate)
    lex.db.close()


def test_additions_are_exact_not_recursive(tmp_path):
    from types import SimpleNamespace
    raw=tmp_path/"wiki.jsonl"
    raw.write_text(json.dumps({"lang_code":"ru","word":"покупать","pos":"verb"},ensure_ascii=False)+"\n")
    evidence=tmp_path/"wiki.sqlite"
    build_evidence(raw,evidence,{"edition":"ruwiktionary","url":SOURCE_URL,"lineage":"ruwiktionary",
        "scope":"sample","approval":"research-only","version":"fixture","sha256":sha256_file(raw)})
    with sibling_fixture() as db, EvidenceStore(evidence) as store:
        # Give each native node an original singleton family.
        for r in db.execute("SELECT id,source_id FROM nodes").fetchall():
            db.execute("INSERT INTO families VALUES (?,?,?,?,?)",(r[0],str(r[0]),r[1],"base",1))
            db.execute("INSERT INTO family_members VALUES (?,?)",(r[0],r[0]))
        builder=ResearchBuilder(SimpleNamespace(db=db),store,[],{"id":ASPECT})
        additions=list(builder.additions())
        assert any(row[:3]==(2,3,"corroborated_siblings") for row in additions)
        assert not any(row[:2]==(106,107) for row in additions)
        db.executescript(RC4_SCHEMA)
        db.executemany("INSERT OR IGNORE INTO rc4_added VALUES (?,?,?,?)",additions)
        candidate=tmp_path/"candidate.sqlite"
        seal(db,candidate)
        with MaterializedRC4(candidate) as lex:
            assert "покупками" in lex.family_surfaces("покупателями")
            assert "предметный" not in lex.family_surfaces("покупателями")
            assert "покупателями" in lex.family_surfaces("покупками")
            assert "косичка" not in lex.family_surfaces("косарь")
