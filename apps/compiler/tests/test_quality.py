from censorly.quality.metrics import matching_metrics, wsd_metrics, calibrate, apply_calibration


def test_metrics_counts_and_undefined():
    data = [{"expected":a,"actual":b} for a,b in [(True,True),(True,False),(False,True),(False,False)]]
    report = matching_metrics(data)
    assert report["precision"]==report["recall"]==report["f1"]==report["false_positive_rate"]==0.5
    assert matching_metrics([])["precision"] is None
    assert matching_metrics([{"expected":True,"actual":False}])["precision"] is None


def test_wsd_abstention_and_unmapped_are_visible():
    rows = [{"gold":["a"],"chosen":["a"]},{"gold":["a"],"chosen":["b"]},
            {"gold":["a"],"chosen":[]},{"gold":[],"chosen":["a"]}]
    m = wsd_metrics(rows)
    assert m["gold_available"] == 3 and m["unmapped_gold"]==1
    assert m["correct"]==1 and m["wrong"]==1 and m["selected"]==2
    assert m["precision"]==0.5 and m["accuracy_with_abstention"]==1/3


def test_calibration_excludes_holdout():
    def row(split,gold,top=.9):
        return {"split":split,"gold":[gold],"scores":[{"synset":"a","score":top},
                 {"synset":"b","score":.78}]}
    rows=[row("dev","a") for _ in range(3)]+[row("test","b")]
    fit=calibrate(rows)
    assert fit["development_cases"]==3
    assert fit["recommended"]["precision"]==1
    assert apply_calibration(rows,fit["recommended"])["wrong"]==1
    assert calibrate(rows[:2])["recommended"] is None


def test_matching_calibration_does_not_train_on_holdout():
    from censorly.quality.metrics import calibrate_matching
    rows = [{"split":"dev","expected":True,"base_actual":False,
             "e5_top":{"score":.8,"margin":.02,"actual":True}} for _ in range(3)]
    rows.append({"split":"test","expected":False,"base_actual":False,
                 "e5_top":{"score":.8,"margin":.02,"actual":True}})
    result=calibrate_matching(rows)
    assert result["recommended"]["tp"]==3
    assert result["heldout"]["fp"]==1


def test_suppletive_comparatives():
    from censorly.morphology.comparatives import degree_lemma, degree_forms
    assert degree_lemma("en","better","well","ADJ","JJR",{})=="good"
    assert degree_lemma("en","better","better","VERB","VB",{})=="better"
    assert degree_lemma("ru","лучше","лучше","ADJ","",{"Degree":"Cmp"})=="хороший"
    assert "better" in degree_forms("en","good","ADJ")
    assert "лучше" in degree_forms("ru","хороший","ADJ")
    assert not degree_forms("en","better","VERB")


def test_ruwordnet_pos_from_documented_id():
    import pytest
    from censorly.lexicon.ruwordnet_db import russian_pos
    assert russian_pos("123-A","A")=="ADJ"
    assert russian_pos("123-A",None)=="ADJ"
    with pytest.raises(ValueError):
        russian_pos("123-A","N")
    with pytest.raises(ValueError):
        russian_pos("123-?","?")
