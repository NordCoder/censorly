from types import SimpleNamespace as NS

import pytest

from censorly.morphology.english import endings
from censorly.morphology.model import Span, Token
from censorly.morphology.pipeline import token_language
from censorly.morphology.russian import _ending
from censorly.morphology.slovorez import extract_ranges
from censorly.morphology.visibility import VisibilityPolicy, safe_ranges


@pytest.mark.parametrize("word,lemma,tag,expected", [
    ("cities", "city", "NNS", (Span(3, 6),)),
    ("running", "run", "VBG", (Span(4, 7),)),
    ("worked", "work", "VBD", (Span(4, 6),)),
    ("went", "go", "VBD", ()),
    ("better", "good", "JJR", ()),
    ("king", "king", "NN", ()),
])
def test_english_endings(word, lemma, tag, expected):
    assert endings(word, lemma, tag) == expected


@pytest.mark.parametrize("word,suffix,pos,tag,expected", [
    ("городами", "ами", "NOUN", NS(case="ablt"), (Span(5, 8),)),
    ("стол", "", "NOUN", NS(case="nomn"), ()),
    ("метро", "", "NOUN", NS(case="nomn"), ()),
    ("красивыми", "ыми", "ADJ", NS(POS="ADJF"), (Span(6, 9),)),
    ("работала", "ала", "VERB", NS(POS="VERB", tense="past"), (Span(7, 8),)),
    ("строится", "ится", "VERB", NS(POS="VERB", tense="pres"), (Span(4, 6), Span(6, 8))),
])
def test_russian_ending_rules(word, suffix, pos, tag, expected):
    assert _ending(word, suffix, tag, pos, True) == expected


def test_visibility():
    policy = VisibilityPolicy()
    for word, pos in [("и", "CCONJ"), ("на", "ADP"), ("не", "PART"),
                      ("ой", "INTJ"), ("она", "PRON"), ("the", "DET"),
                      ("would", "AUX"), ("—", "X"), ("9", "NUM")]:
        assert policy.visible(word, pos)
    for word, pos in [("Москва", "PROPN"), ("бежать", "VERB"), ("2026", "NUM"),
                      ("2026", "DET"), ("быстро", "ADV")]:
        assert not policy.visible(word, pos)
    assert not VisibilityPolicy(frozenset()).visible("и", "CCONJ")


def test_safe_ranges():
    assert safe_ranges("городами", (Span(5, 8),)) == (Span(5, 8),)
    for ranges in [(Span(0, 8),), (Span(3, 9),), (Span(3, 5), Span(4, 6)), (Span(-1, 2),)]:
        assert safe_ranges("городами", ranges) == ()


def test_mask():
    t = Token(0, "городами", "город", "NOUN", "", {}, 0, 8, 0, " ", "ru",
              False, (Span(5, 8),))
    assert t.masked() == "█████ами"
    assert t.artifact_fields()["visibleRanges"] == [{"start": 5, "end": 8}]


def test_mixed_script():
    assert token_language("Python", "ru") == "en"
    assert token_language("Москва", "en") == "ru"
    assert token_language("Pyтhon", "ru") == "und"


def test_slovorez_adapter_confidence_and_alignment():
    pieces = [NS(text="город", type=NS(name="ROOT"), score=0.99),
              NS(text="ами", type=NS(name="END"), score=0.96)]
    prediction = [{"word": "городами", "morphemes": pieces}]
    assert extract_ranges("Городами", prediction, 0.85, True) == (Span(5, 8),)
    assert extract_ranges("Городами", prediction, 0.98, True) == ()
    assert extract_ranges("городом", prediction, 0.85, True) == ()


@pytest.mark.parametrize("word",["великие","географические","открытия","История","Биография","great","geographical"])
@pytest.mark.parametrize("tag",["DET","PRON","AUX","PART","ADJ","NOUN","VERB"])
def test_content_words_never_exposed_by_incorrect_pos(word,tag):
    assert not VisibilityPolicy().visible(word,tag)


def test_title_form_visibility_override():
    policy=VisibilityPolicy(force_hidden=frozenset({"то"}))
    assert not policy.visible("То","PRON")
    assert policy.visible("и","CCONJ")
    assert policy.visible("9","NUM")
