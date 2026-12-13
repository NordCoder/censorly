"""Real morphology acceptance; independent of the semantic dictionary coverage."""
from pathlib import Path
import pytest

from censorly.lexicon import Lexicon, import_source
from censorly.matching import MatchEngine, MatchTarget
from censorly.morphology import analyze_document,load_pipeline
from censorly.morphology.russian import RussianMorphology

ROOT=Path(__file__).resolve().parents[3]

@pytest.mark.nlp
def test_user_examples_with_real_morphology(tmp_path):
    pytest.importorskip("pymorphy3")
    pytest.importorskip("ru_core_news_sm")
    nlp=load_pipeline("ru")
    adapter=RussianMorphology()
    db=tmp_path/"words.sqlite"
    import_source(db,"oewn-2024",ROOT/"datasets/fixtures/lexicon/oewn-synthetic.xml")
    with Lexicon(db) as graph:
        engine=MatchEngine(graph,forms=lambda lang,lemma,pos:adapter.forms(lemma,pos) if lang=="ru" else ())
        for sentence,surface,guess in [
            ("Солнечные лучи освещали город.","Солнечные","солнце"),
            ("Мы любуемся солнцем.","солнцем","солнечного"),
            ("Он высказал предположение.","предположение","полагать"),
            ("Учёные полагали иначе.","полагали","предположениями"),
            ("Ведутся научные исследования.","научные","наука"),
            ("Рабочие занимались строительством.","строительством","строили"),
        ]:
            token=next(t for t in analyze_document(sentence,"ru",nlp=nlp).tokens if t.text==surface)
            target=MatchTarget("ru",token.text,token.lemma,token.pos,token.forms,sense_ids=())
            assert engine.match(guess,target), (sentence,token.lemma,token.pos,guess)


@pytest.mark.nlp
def test_great_geographical_discoveries_visibility():
    pytest.importorskip("pymorphy3")
    pytest.importorskip("ru_core_news_sm")
    nlp=load_pipeline("ru")
    for sentence in ("Великие географические открытия",
                     "Великие географические открытия изменили мир.",
                     "В истории великие путешествия имели большое значение.",
                     "История великих географических открытий"):
        document=analyze_document(sentence,"ru",nlp=nlp)
        token=next(t for t in document.tokens if t.text.lower().startswith("велик"))
        assert not token.initially_visible,(sentence,token.pos,token.lemma)
    document=analyze_document("В истории и культуре", "ru",nlp=nlp)
    assert all(t.initially_visible for t in document.tokens if t.text.lower() in {"в","и"})


@pytest.mark.nlp
def test_generic_ordinal_visibility():
    pytest.importorskip("pymorphy3")
    pytest.importorskip("ru_core_news_sm")
    nlp=load_pipeline("ru")
    for sentence,expected in [
        ("Первый и второй корабли прибыли в порт.",{"Первый","второй"}),
        ("В третьем веке началось строительство.",{"третьем"}),
        ("Самые большие города находятся на берегу.",{"Самые"}),
        ("Другие участники экспедиции остались дома.",{"Другие"}),
    ]:
        doc=analyze_document(sentence,"ru",nlp=nlp)
        for t in doc.tokens:
            if t.text in expected:
                assert t.initially_visible,(sentence,t.text,t.lemma,t.pos)
    doc=analyze_document("Великие научные открытия произошли в 1492 году.","ru",nlp=nlp)
    assert all(not t.initially_visible for t in doc.tokens if t.text in {"Великие","научные","открытия","1492"})
