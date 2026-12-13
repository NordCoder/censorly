import json
from pathlib import Path
import pytest

from censorly.lexicon.rc5_neural import (
    parse_roots, pair_features, predict, calibrate, predictions, confusion, grouped_bootstrap,
)
from censorly.lexicon.family_stress import validate_corpus
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[3]

def row(expected,*,base=False,known=False,tree=True,direct=False,root=.9,semantic=.9,split="dev"):
    return {"expected":expected,"split":split,"group":"a",
            "predictions":{"known_only":known,"rc3":base,"rc4":base,"derivbase_tree":tree,
                           "derinet_direct":direct,"morphynet_direct":False},
            "neural":{"root_score":root,"semantic":semantic}}

def test_model_structure_and_confidence():
    data={"word":"переход","morphemes":[["пере","PREF",.9],["ход","ROOT",.8]]}
    assert parse_roots(data,"переход")==[("ход",.8)]
    with pytest.raises(ValueError):
        parse_roots(data,"ход")
    with pytest.raises(ValueError):
        parse_roots({"word":"переход","morphemes":[["ход","ROOT",.8]]},"переход")
    with pytest.raises(ValueError):
        parse_roots({"word":"ход","morphemes":[["ход","ROOT",float("nan")]]},"ход")

def test_pair_features_are_symmetric_and_missing_is_unknown():
    roots={"a":[("root",.9)],"b":[("root",.7)],"c":[("other",1.)]}
    vectors={"a":(1.,0.),"b":(0.,1.),"c":(1.,0.)}
    x=pair_features(["a"],["b","c"],roots,vectors)
    y=pair_features(["b","c"],["a"],roots,vectors)
    assert x["root_score"]==y["root_score"]==.7
    assert x["semantic"]==y["semantic"]==1.
    assert x["semantic_min"]==0.
    z=pair_features([],["a"],roots,vectors)
    assert z["root_score"] is None and z["semantic"] is None
    assert not z["root_covered"] and not z["semantic_covered"]

def test_neural_evidence_cannot_bypass_graph_except_explicit_control():
    r=row(True,tree=False)
    p=predict(r,"rc3")
    assert p["root_only"] and p["semantic_only"]
    assert not p["pool_both"] and not p["base_add_both"]
    assert p["base_add_root_semantic_outside_graph"]

def test_independent_known_paradigm_and_additive_baseline_are_preserved():
    r=row(True,known=True,base=True,tree=False,root=None,semantic=None)
    assert all(predict(r,"rc4").values())
    r=row(True,base=True,tree=False,root=None,semantic=None)
    p=predict(r,"rc4")
    assert p["base_add_both"] and not p["pool_both"]

def test_calibration_only_dev_and_threshold_budget():
    rows=[row(True,root=.8,semantic=.88),
          row(False,root=.8,semantic=.68),
          row(True,base=True,root=None,semantic=None)]
    c=calibrate(rows,"rc4")
    assert c["base_add_both"]["dev"]["tp"]==2
    assert c["base_add_both"]["dev"]["fp"]==0
    assert c["base_add_both"]["semantic"]<=.88
    assert c["base_add_both"]["semantic"]>.68
    with pytest.raises(ValueError):
        calibrate([row(True,split="test")],"rc4")
    assert predictions(rows[0],"rc4",c)["calibrated_base_add_both"]

def test_cluster_bootstrap_and_optional():
    rows=[row(True),row(False),row(None)]
    values=[True,False,True]
    m=confusion(rows,values)
    assert m["recall"]==m["specificity"]==1 and m["optional_hits"]==1
    assert grouped_bootstrap(rows,values,iterations=20)=={
        "recall":[1.,1.],"specificity":[1.,1.],"f1":[1.,1.]}

def test_new_corpus_frozen_surface_disjoint_from_all_old():
    base=ROOT/"datasets/quality"
    rows=json.loads((base/"rc5-wave2-v1.json").read_text())
    assert len(validate_corpus(rows))==80
    assert len({r["group"] for r in rows})==16
    assert all(r["split"]=="test" for r in rows)
    assert sum(r["expected"] is True for r in rows)==96
    assert sum(r["expected"] is False for r in rows)==62
    fresh={normalize(r[k]) for r in rows for k in ("guess","target")}
    for name in ("family-v4.json","family-v4-boundary.json","native-derivation-v3.json",
                 "native-derivation-holdout-v4.json","family-stress-v1.json",
                 "family-rc4-holdout-v1.json","rc5-wave1-v1.json"):
        old=json.loads((base/name).read_text())
        assert not fresh.intersection(normalize(r[k]) for r in old
                                      if r.get("language","ru")=="ru" for k in ("guess","target"))
