from pathlib import Path
import json

from censorly.lexicon.rc5_sources import SourceGraph, policies
from censorly.lexicon.family_stress import validate_corpus
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[3]

def graph():
    # Identical written words have distinct native identities.
    nodes={i:(w,w,pos) for i,w,pos in (
        ("a","коса","NOUN"),("b","косарь","NOUN"),("c","косилка","NOUN"),
        ("d","коса","NOUN"),("e","косичка","NOUN"),
        ("f","косилочный","ADJ"),("g","косилочница","NOUN"))}
    return SourceGraph(nodes,[("a","b","d"),("a","c","d"),("d","e","d"),
                              ("c","f","d"),("f","g","d")])

def test_native_homonym_id_isolation():
    g=graph()
    assert g.endpoints("коса",[])=={"a","d"}
    assert g.evidence({"a","d"},{"e"})["direct"]
    assert g.evidence({"a","d"},{"b"})["direct"]
    assert not g.evidence({"b"},{"e"})["tree"]

def test_bounded_paths_not_family_closure():
    g=graph()
    assert g.evidence({"b"},{"c"})["siblings"]
    assert not g.evidence({"b"},{"c"})["chain2"]
    assert g.evidence({"a"},{"f"})["chain2"]
    assert g.evidence({"f"},{"a"})["chain2"]
    assert not g.evidence({"a"},{"g"})["radius2"]
    assert g.evidence({"a"},{"g"})["tree"]

def test_unknown_is_not_negative_and_independent_inflection_protected():
    g=graph()
    empty=g.evidence(set(),{"a"})
    contradiction=g.evidence({"b"},{"e"})
    assert policies(empty,empty,empty,False,True)["rc3_supported_when_covered"]
    assert not policies(contradiction,empty,empty,False,True)["rc3_supported_when_covered"]
    assert all(policies(contradiction,empty,empty,True,True,True).values())

def test_ensembles_do_not_build_cross_source_paths():
    g=graph()
    d=g.evidence({"a"},{"e"})
    b=g.evidence({"b"},{"e"})
    m=g.evidence({"c"},{"e"})
    out=policies(d,b,m,False,False)
    assert not out["derinet_morphynet"]
    assert not out["derinet_cross_source_support"]

def test_uder_parser_reuses_native_format(tmp_path):
    p=tmp_path/"test.tsv"
    row=lambda id,lemma,pos,parent="",relation="":"\t".join(
        (id,lemma+"#"+pos,lemma,pos,"","",parent,relation,"","{}"))
    p.write_text("\n".join([row("1","груз","NOUN"),
        row("2","грузчик","NOUN","1","Type=Derivation"),
        row("3","грузовик","NOUN","1","Type=Derivation")])+"\n",encoding="utf-8")
    g=SourceGraph.uder(p)
    assert g.stats["nodes"]==3 and g.stats["edges"]==2
    assert g.evidence({"2"},{"3"})["siblings"]

def test_wave1_corpus_pair_and_group_integrity():
    cases=json.loads((ROOT/"datasets/quality/rc5-wave1-v1.json").read_text())
    assert len(validate_corpus(cases))==100
    groups={}
    surfaces={"dev":set(),"test":set()}
    for row in cases:
        assert row["split"] in surfaces
        assert groups.setdefault(row["group"],row["split"])==row["split"]
        surfaces[row["split"]].update(normalize(row[k]) for k in ("guess","target"))
    assert not surfaces["dev"]&surfaces["test"]
    assert len(groups)==20
    for split in surfaces:
        rows=[r for r in cases if r["split"]==split]
        assert len(rows)==100
        assert sum(r["expected"] is True for r in rows)>=40
        assert sum(r["expected"] is False for r in rows)>=30
