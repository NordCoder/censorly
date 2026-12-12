"""Tests against actual installed NLP packages and pipelines."""

import importlib.util

import pytest

from censorly.morphology import analyze_document, VisibilityPolicy
from censorly.morphology.english import EnglishMorphology
from censorly.morphology.russian import RussianMorphology

pytestmark = pytest.mark.nlp


def require(*packages):
    for package in packages:
        if importlib.util.find_spec(package) is None:
            pytest.skip(f"optional NLP package missing: {package}")


def test_russian_real_models():
    require("spacy", "ru_core_news_sm", "pymorphy3")
    text = "  В городе и за городами.\nОн видел лук.\n2026"
    doc = analyze_document(text, "ru")
    assert doc.reconstruct() == text
    tokens = {t.text: t for t in doc.tokens}
    assert tokens["В"].initially_visible
    assert tokens["и"].initially_visible
    assert tokens["Он"].initially_visible
    assert not tokens["2026"].initially_visible
    assert tokens["городе"].lemma == "город"
    assert tokens["городами"].lemma == "город"
    assert {"город", "городом", "города", "городами"} <= set(tokens["городами"].forms)
    assert tokens["городами"].masked() == "█████ами"
    assert tokens["городе"].masked() == "█████е"
    assert tokens["Он"].sentence_id == 1
    assert all(not t.visible_ranges for t in analyze_document(
        text, "ru", policy=VisibilityPolicy(show_endings=False)).tokens)


def test_russian_forms():
    require("pymorphy3")
    ru = RussianMorphology()
    assert {"человек", "люди", "людьми"} <= set(ru.forms("человек", "NOUN"))
    assert "собакой" in ru.forms("собака", "NOUN")


def test_english_real_models():
    require("spacy", "en_core_web_sm", "lemminflect")
    text = "The cities were growing.\nShe went to London."
    doc = analyze_document(text, "en")
    assert doc.reconstruct() == text
    tokens = {t.text: t for t in doc.tokens}
    assert tokens["The"].initially_visible
    assert tokens["were"].initially_visible
    assert tokens["She"].initially_visible
    assert tokens["cities"].lemma == "city"
    assert tokens["cities"].masked() == "███ies"
    assert tokens["growing"].masked() == "████ing"
    assert tokens["went"].lemma == "go"
    assert tokens["went"].masked() == "████"
    assert "went" in tokens["went"].forms
    assert not tokens["London"].initially_visible


def test_english_forms():
    require("lemminflect")
    en = EnglishMorphology()
    assert {"go", "went", "gone", "going", "goes"} <= set(en.forms("go", "VERB"))
    assert "cities" in en.forms("city", "NOUN")
