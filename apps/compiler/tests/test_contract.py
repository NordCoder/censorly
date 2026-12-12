import copy
import json
from pathlib import Path

import pytest

from censorly.normalization import normalize
from censorly.validation import validate_puzzle

ROOT = Path(__file__).resolve().parents[3]


def load(relative):
    return json.loads((ROOT / relative).read_text(encoding="utf-8"))


def test_normalization():
    for case in load("contracts/normalization.json"):
        assert normalize(case["input"]) == case["expected"]


def test_valid_artifact():
    validate_puzzle(load("datasets/fixtures/puzzle-v1.json"), load("contracts/puzzle.schema.json"))


@pytest.mark.parametrize("mutate", [
    lambda p: p["hintEligibleTokenIds"].append(0),
    lambda p: p["answerIndex"]["город"].append(999),
    lambda p: p["tokens"][2]["visibleRanges"][0].update(end=99),
    lambda p: p["answerIndex"].pop("городе"),
    lambda p: p["tokens"][0].update(initiallyVisible=True),
])
def test_invalid_artifact(mutate):
    puzzle = copy.deepcopy(load("datasets/fixtures/puzzle-v1.json"))
    mutate(puzzle)
    with pytest.raises(ValueError):
        validate_puzzle(puzzle, load("contracts/puzzle.schema.json"))
