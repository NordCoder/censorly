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


def test_cut_prefilter_matches_exhaustive_certificates(tmp_path):
    from itertools import combinations
    for label,kwargs in [
        ("tree",{}),("cycle",{"alternate":True}),("direct",{"direct":True}),
        ("unknown",{"unassigned":True}),
    ]:
        directory=tmp_path/label
        directory.mkdir()
        lex,path=branch_fixture(directory,**kwargs)
        with EvidenceStore(path) as evidence:
            builder=ResearchBuilder(lex,evidence,[],{"id":ASPECT})
            members=frozenset({1,2,3})
            exhaustive=set()
            for a,b in combinations(sorted(members),2):
                proof=builder.branch.endpoint_cut(a,b,members)
                if proof["status"]=="cut" and not proof["direct_support"]:
                    exhaustive.add((a,b))
            assert {row[1:3] for row in builder.vetoes()}==exhaustive
            assert exhaustive<=builder.cut_candidates(members)
            if kwargs.get("alternate"):
                assert not builder.split_at(1,members)
                assert not list(builder.vetoes(max_candidates=0))
        lex.db.close()


def test_cut_prefilter_does_not_count_unconnected_nodes(tmp_path):
    lex,path=branch_fixture(tmp_path)
    # A disconnected native identity with explicit branch evidence. It
    # shares the lexical entry of косарь but has no native edges. Family
    # membership must reference a real node, just as in the persisted DB.
    lex.db.execute("PRAGMA foreign_keys=ON")
    source=lex.db.execute("SELECT source_id FROM nodes WHERE id=2").fetchone()[0]
    lex.db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(999,source,"isolated-999",2))
    lex.db.execute("INSERT INTO family_members VALUES (?,?)",(1,999))
    lex.db.execute("UPDATE families SET node_count=4 WHERE id=1")
    assert lex.db.execute("PRAGMA foreign_key_check").fetchall()==[]
    with EvidenceStore(path) as evidence:
        builder=ResearchBuilder(lex,evidence,[],{"id":ASPECT})
        members=frozenset({1,2,3,999})
        assert builder.split_at(1,members)==[{2},{3}]
        assert builder.cut_candidates(members)=={(2,3)}
        assert {row[1:3] for row in builder.vetoes(max_candidates=1)}=={(2,3)}
    lex.db.close()


def test_holdout_has_no_shared_surface_with_development():
    from pathlib import Path
    from censorly.lexicon.family_stress import validate_corpus
    from censorly.normalization import normalize
    quality=Path(__file__).resolve().parents[3]/"datasets/quality"
    holdout=json.loads((quality/"family-rc4-holdout-v1.json").read_text())
    assert len(validate_corpus(holdout))>=80
    assert sum(r["expected"] is True for r in holdout)>=80
    assert sum(r["expected"] is False for r in holdout)>=60
    surfaces={normalize(r[k]) for r in holdout for k in ("guess","target")}
    for name in ("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
                 "native-derivation-holdout-v4.json","family-stress-v1.json"):
        old=json.loads((quality/name).read_text())
        assert not surfaces.intersection(normalize(r[k]) for r in old
                                        if r.get("language","ru")=="ru" for k in ("guess","target"))
