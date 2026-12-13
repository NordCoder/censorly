import json
from pathlib import Path
from censorly.compilation.acceptance import assess_artifact, accepted, index_digest

ROOT=Path(__file__).resolve().parents[3]

def test_artifact_acceptance_checks_both_exact_wire_formats():
    puzzle=json.loads((ROOT/"datasets/fixtures/puzzle-v1.json").read_text())
    schema=json.loads((ROOT/"contracts/puzzle.schema.json").read_text())
    report,wire=assess_artifact(puzzle,schema)
    assert report["logical_postings"]==4
    assert report["answers_per_hidden_token_max"]==2
    assert set(wire)=={"expanded","grouped"}
    assert report["recommended_format"]==min(wire,key=lambda k:len(wire[k]))
    assert all(report["formats"][k]["sites_ok"] for k in wire)
    assert all(report["formats"][k]["bytes"]==len(v) for k,v in wire.items())

def test_acceptance_requires_positive_and_negative_evidence():
    assert not accepted({"matcher":{"positives":0,"positive_hits":0,"negatives":1,"false_positives":0}})
    assert not accepted({"matcher":{"positives":1,"positive_hits":1,"negatives":0,"false_positives":0}})
    assert accepted({"matcher":{"positives":1,"positive_hits":1,"negatives":1,"false_positives":0}})


def test_index_digest_preserves_full_relation_not_just_counts():
    index={"а":[0,1],"б":[2]}
    assert index_digest(index)==index_digest({"б":[2],"а":[1,0]})
    assert index_digest(index)!=index_digest({"а":[0,2],"б":[1]})
