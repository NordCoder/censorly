import json
from pathlib import Path
import pytest

from censorly.lexicon.family_stress import validate_corpus, audit_stress, Witnesses
from censorly.lexicon.family_builder import FamilyLexicon
from censorly.matching.family import FamilyMatcher
from test_family_builder import native, build

ROOT=Path(__file__).resolve().parents[3]


def pair(a,b,expected,category="homonym_branches"):
    return [{"id":"testa","pair":"test","guess":a,"target":b,"expected":expected,
             "category":category,"rationale":"synthetic control"},
            {"id":"testb","pair":"test","guess":b,"target":a,"expected":expected,
             "category":category,"rationale":"synthetic control"}]


def test_frozen_corpus_is_balanced_and_bidirectional():
    cases=json.loads((ROOT/"datasets/quality/family-stress-v1.json").read_text())
    pairs=validate_corpus(cases)
    assert len(pairs)>=250
    for value in (True,False,None):
        assert sum(r["expected"] is value for r in cases)>=50
    assert len({r["category"] for r in cases})==12
    wrong=[dict(row) for row in cases[:2]]
    wrong[1]["expected"]=not wrong[0]["expected"]
    with pytest.raises(ValueError,match="reverse"):
        validate_corpus(wrong)
    with pytest.raises(ValueError,match="both directions"):
        validate_corpus(cases[:1])


def test_explain_actual_materialized_members_and_missing_paths(tmp_path):
    db=native(tmp_path)
    out=tmp_path/"family.sqlite"
    build(db,out)
    with FamilyLexicon(out) as lex:
        witness=Witnesses(lex)
        evidence=witness.explain("пингвин","пингвиновые")
        assert any(r["provenance"]=="anchored_suffix" for r in evidence["target_endpoints"])
        assert evidence["shared_families"]
        assert any(p["status"]=="found" and len(p["edges"])==1 for p in evidence["native_paths"].values())
        report=audit_stress(FamilyMatcher(lex),pair("пингвин","пингвиновые",False))
        assert report["anomalous_pairs"]==1
        assert report["matcher"]["false_positives"]==2
        assert report["anomalies"][0]["failed_directions"]==2
        assert "direct_native_edge" in report["anomalies"][0]["flags"]
        assert "anchored_suffix_endpoint" in report["anomalies"][0]["flags"]
        missing=audit_stress(FamilyMatcher(lex),pair("пингвин","неизвестное",True))
        assert "materialized_endpoint_missing" in missing["anomalies"][0]["flags"]
        assert "no_native_path_found" in missing["anomalies"][0]["flags"]


def test_audit_distinguishes_asymmetric_fallback_from_family_error(tmp_path):
    db=native(tmp_path)
    out=tmp_path/"family.sqlite"
    build(db,out)
    with FamilyLexicon(out) as lex:
        matcher=FamilyMatcher(lex,lambda word: ("неизвестное",) if word=="пингвин" else ())
        report=audit_stress(matcher,pair("пингвин","неизвестное",None,"ambiguous_surface"))
        assert report["asymmetric_pairs"]==1
        assert report["anomalies"][0]["failed_directions"]==0
        assert "inflection_fallback_only" in report["anomalies"][0]["flags"]


def test_triads_detect_leakage_without_requiring_optional_spokes():
    from censorly.lexicon.family_stress import homonym_triads
    rows=[]
    for a,b,expected,actual in [
        ("лук","лучник",None,True),("лук","луковица",None,True),
        ("лучник","луковица",False,False),
    ]:
        rows.extend({"guess":x,"target":y,"expected":expected,"actual":actual}
                    for x,y in [(a,b),(b,a)])
    assert homonym_triads(rows)[0]["status"]=="isolated"
    rows[-1]["actual"]=True
    assert homonym_triads(rows)[0]["status"]=="leak"
    rows[-1]["actual"]=False
    rows[0]["actual"]=False
    assert homonym_triads(rows)[0]["status"]=="incomplete_spokes"
