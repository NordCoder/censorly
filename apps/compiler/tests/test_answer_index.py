from copy import deepcopy
import json
from pathlib import Path

import pytest

from censorly.answer_index import factorize, expand_groups, group_index
from censorly.validation import validate_puzzle

ROOT=Path(__file__).resolve().parents[3]
SCHEMA=json.loads((ROOT/"contracts/puzzle.schema.json").read_text())


def test_shared_fixture_is_lossless():
    old=json.loads((ROOT/"datasets/fixtures/puzzle-v1.json").read_text())
    new=json.loads((ROOT/"datasets/fixtures/puzzle-v2-grouped.json").read_text())
    assert factorize(old)==new
    assert expand_groups(new["answerGroups"])==old["answerIndex"]
    validate_puzzle(old,SCHEMA)
    validate_puzzle(new,SCHEMA)


def test_grouping_is_deterministic_and_does_not_union_overlaps():
    index={"а":[0,1],"б":[1,2],"в":[0,1],"г":[2]}
    groups=group_index(index)
    assert groups==group_index(dict(reversed(list(index.items()))))
    assert len(groups)==3
    assert expand_groups(groups)==index
    assert expand_groups(groups)["а"]==[0,1]


def test_reject_duplicate_and_logical_overflow():
    groups=[{"surfaces":["город"],"tokenIds":[0]}]
    with pytest.raises(ValueError):
        expand_groups(groups+groups)
    with pytest.raises(ValueError):
        expand_groups([{"surfaces":["город"],"tokenIds":[0,0]}])
    with pytest.raises(ValueError):
        expand_groups([{"surfaces":["город"],"tokenIds":[None]}])
    with pytest.raises(ValueError,match="logical posting"):
        expand_groups([{"surfaces":[str(i) for i in range(1001)],"tokenIds":list(range(1000))}])


def test_grouped_schema_rejects_mixed_and_bad_targets():
    from jsonschema import ValidationError
    doc=json.loads((ROOT/"datasets/fixtures/puzzle-v2-grouped.json").read_text())
    with pytest.raises(ValidationError):
        validate_puzzle(dict(doc,answerIndex=None),SCHEMA)
    bad=deepcopy(doc)
    bad["answerGroups"][0]["tokenIds"]=[999]
    with pytest.raises(ValueError):
        validate_puzzle(bad,SCHEMA)


def test_shared_runtime_boundary_rejections():
    import hashlib
    from jsonschema import ValidationError
    cases=json.loads((ROOT/"contracts/invalid-artifacts.json").read_text())
    for case in cases:
        doc=case["artifact"]
        if case.get("computeSourceHash"):
            text="".join(t["text"]+t["whitespaceAfter"] for t in doc["tokens"])
            doc["compilation"]["sourceTextSha256"]=hashlib.sha256(text.encode()).hexdigest()
        grouped={k:v for k,v in doc.items() if k!="answerIndex"}
        grouped.update(schemaVersion=2,answerGroups=group_index(doc["answerIndex"]))
        for candidate in (doc,grouped):
            with pytest.raises((ValueError,ValidationError)):
                validate_puzzle(candidate,SCHEMA)
