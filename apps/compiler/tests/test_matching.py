from dataclasses import replace
from pathlib import Path
import sqlite3

import pytest

from censorly.lexicon import Lexicon, import_source
from censorly.matching import MatchEngine, MatchTarget, MatchingPolicy
from censorly.matching.aliases import import_aliases
from censorly.matching.policy import Override
from censorly.lexicon.store import connect

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/lexicon/oewn-synthetic.xml"


@pytest.fixture
def graph(tmp_path):
    db = tmp_path / "lexicon.sqlite"
    import_source(db, "oewn-2024", EN)
    import_aliases(db, ROOT / "config/aliases/ru-v1.json")
    import_aliases(db, ROOT / "config/aliases/en-v1.json")
    # Independent synthetic examples; not a claim about real Russian coverage.
    with connect(db, create=True) as conn:
        conn.execute("INSERT INTO sources VALUES (?,?,?,?,?,?,?)",
                     ("test-ru", "ru", "1", "synthetic", "test", "0", "{}"))
        groups = {
            "dog": [("dog", "собака", "NOUN"), ("hound", "пёс", "NOUN")],
            "cat": [("cat", "кошка", "NOUN")],
            "animal": [("animal", "животное", "NOUN")],
            "beauty": [("beauty", "красота", "NOUN")],
            "beautiful": [("beautiful", "красивый", "ADJ"), ("pretty", "прекрасный", "ADJ")],
            "art": [("art", "искусство", "NOUN")],
            "bow": [("bow", "лук", "NOUN")],
            "onion": [("onion", "лук", "NOUN")],
            "archer": [("archer", "лучник", "NOUN")],
            "bulb": [("bulb", "луковица", "NOUN")],
            "sight": [("sight", "зрение", "NOUN")],
            "see": [("see", "видеть", "VERB")],
            "bad": [("bad", "плохой", "ADJ")],
            "good": [("good", "хороший", "ADJ")],
        }
        from censorly.normalization import normalize
        for group, members in groups.items():
            conn.execute("INSERT INTO synsets VALUES (?,?,?,?,?,?)",
                         (group, "test-ru", group, members[0][2], "", ""))
            for ident, lemma, pos in members:
                conn.execute("INSERT INTO lexemes(language,lemma,normalized,pos) VALUES (?,?,?,?) "
                             "ON CONFLICT(language,lemma,pos) DO NOTHING", ("ru", lemma, normalize(lemma), pos))
                lexeme = conn.execute("SELECT id FROM lexemes WHERE language='ru' AND lemma=? AND pos=?",
                                      (lemma, pos)).fetchone()[0]
                conn.execute("INSERT INTO senses VALUES (?,?,?,?,?)", (ident, "test-ru", ident, lexeme, group))
        for a,b,k in [("dog","animal","hypernym"),("cat","animal","hypernym"),
                      ("beauty","art","related"),("sight","see","cross_pos_synonym"),
                      ("good","bad","antonym")]:
            conn.execute("INSERT INTO synset_relations VALUES (?,?,?,?,?)", ("test-ru",a,b,k,k))
        for a,b,k in [("beauty","beautiful","derivation"),("bow","archer","derivation"),
                      ("onion","bulb","derivation")]:
            conn.execute("INSERT INTO sense_relations VALUES (?,?,?,?,?)", ("test-ru",a,b,k,k))
    conn.close()
    with Lexicon(db) as value:
        yield value


def test_exact_and_inflection(graph):
    engine = MatchEngine(graph)
    target = MatchTarget("ru", "Собаками", "собака", "NOUN", ("собакой",))
    assert engine.match("СОБАКАМИ", target).kind == "exact"
    assert engine.match("собакой", target).kind == "inflection"
    assert engine.match("собака", target).kind == "inflection"


def test_synonym_and_forbidden_associations(graph):
    engine = MatchEngine(graph)
    dog = MatchTarget("ru", "собака", "собака", "NOUN")
    assert engine.match("ПЁС", dog).kind == "synonym"
    assert engine.match("кошка", dog) is None
    assert engine.match("животное", dog) is None
    good = MatchTarget("ru", "хороший", "хороший", "ADJ", ("лучше",))
    assert engine.match("плохой", good) is None
    assert engine.match("лучше", good).kind == "inflection"


def test_typed_composite_and_cross_pos(graph):
    engine = MatchEngine(graph)
    target = MatchTarget("ru", "красота", "красота", "NOUN")
    match = engine.match("прекрасный", target)
    assert match.kind == "composite"
    assert [s.kind for s in match.path] == ["derivation", "synonym"]
    assert engine.match("искусство", target) is None
    assert engine.match("видеть", MatchTarget("ru","зрение","зрение","NOUN")).kind == "cross_pos_synonym"
    reverse = MatchTarget("ru", "прекрасный", "прекрасный", "ADJ")
    assert [s.kind for s in engine.match("красота", reverse).path] == ["synonym", "derivation"]


def test_polysemy_is_not_a_bridge(graph):
    engine = MatchEngine(graph)
    target = MatchTarget("ru", "лука", "лук", "NOUN")
    assert engine.match("лук", target)
    assert engine.match("лучник", target) is None
    assert engine.match("луковица", target) is None
    bow = replace(target, sense_ids=("bow",))
    onion = replace(target, sense_ids=("onion",))
    assert engine.match("лучник", bow)
    assert engine.match("луковица", bow) is None
    assert engine.match("луковица", onion)
    assert engine.match("лучник", onion) is None
    assert engine.match("лучник", replace(target, sense_ids=("bow","onion"))) is None
    assert engine.match("лучник", replace(target, sense_ids=())) is None
    with pytest.raises(ValueError, match="selected sense"):
        engine.candidates(replace(target, sense_ids=("dog",)))
    assert engine.match("луковица", MatchTarget("ru","лучник","лучник","NOUN")) is None


def test_aliases_are_context_gated(graph):
    engine = MatchEngine(graph)
    target = MatchTarget("ru", "США", "США", "PROPN", entity_id="Q30")
    assert engine.match("Америка", target).kind == "entity_alias"
    assert engine.match("Соединённые Штаты Америки", target)
    assert engine.match("Канада", target) is None
    assert engine.match("Америка", replace(target, entity_id=None)) is None
    assert engine.match("USA", target) is None
    assert engine.match("America", MatchTarget("en","USA","USA","PROPN",entity_id="Q30"))


def test_overrides_and_protection(graph):
    policy = MatchingPolicy.load(ROOT / "config/matching-policies/default.json")
    engine = MatchEngine(graph, policy)
    assert engine.match("примечание", MatchTarget("ru","заметного","заметный","ADJ")).kind == "override"
    custom = MatchingPolicy(overrides=(
        Override("ru","пес","собака","deny","test"),
        Override("ru","собака","собака","deny","cannot disable exact"),
    ))
    assert MatchEngine(graph, custom).match("пёс", MatchTarget("ru","собака","собака","NOUN")) is None
    assert MatchEngine(graph, custom).match("собака", MatchTarget("ru","собака","собака","NOUN")).kind == "exact"
    with pytest.raises(ValueError):
        MatchingPolicy(direct=frozenset({"hypernym"}))


def test_english_candidate_forms_and_isolation(graph):
    engine = MatchEngine(graph, forms=lambda lang, lemma, pos: ("hounds",) if lemma == "hound" else ())
    target = MatchTarget("en","dog","dog","NOUN")
    assert engine.match("hound", target).kind == "synonym"
    assert engine.match("hounds", target).kind == "synonym"
    assert engine.match("cat", target) is None
    assert engine.match("животное", target) is None
    assert engine.match("vision", MatchTarget("en","see","see","VERB")).kind == "derivation"
    assert engine.match("saw", MatchTarget("en","vision","vision","NOUN")).kind == "derivation"


def test_alias_import_duplicate_rollback(graph):
    db_path = Path(graph.db.execute("PRAGMA database_list").fetchone()[2])
    before = graph.stats()["counts"]["entity_aliases"]
    with pytest.raises(sqlite3.IntegrityError):
        import_aliases(db_path, ROOT / "config/aliases/ru-v1.json")
    assert graph.stats()["counts"]["entity_aliases"] == before


@pytest.mark.parametrize("a,apos,b,bpos", [
    ("солнце", "NOUN", "солнечный", "ADJ"),
    ("полагать", "VERB", "предположение", "NOUN"),
    ("предполагать", "VERB", "предположение", "NOUN"),
    ("река", "NOUN", "речной", "ADJ"),
    ("строить", "VERB", "строительство", "NOUN"),
    ("исследовать", "VERB", "исследование", "NOUN"),
    ("наука", "NOUN", "научный", "ADJ"),
])
def test_reviewed_pairs_bidirectional_even_without_synsets(graph,a,apos,b,bpos):
    engine = MatchEngine(graph)
    for guess, target, pos in [(a,b,bpos),(b,a,apos)]:
        evidence = engine.match(guess,MatchTarget("ru",target,target,pos,sense_ids=()))
        assert evidence.kind == "reviewed_derivation"
        assert not evidence.path
        assert evidence.source == "ru-families-v1"
        assert engine.match(guess, MatchTarget("en",target,target,pos,sense_ids=())) is None


def test_family_forms_and_no_transitive_closure(graph):
    def forms(lang,lemma,pos):
        return {"солнечный":("солнечными","солнечного"),
                "предположение":("предположениями",),
                "полагать":("полагаю","полагали")}.get(lemma,())
    engine = MatchEngine(graph, forms=forms)
    assert engine.match("солнечными",MatchTarget("ru","солнцем","солнце","NOUN",sense_ids=()))
    assert engine.match("полагаю",MatchTarget("ru","предположениями","предположение","NOUN",sense_ids=()))
    assert engine.match("полагать",MatchTarget("ru","предположить","предположить","VERB",sense_ids=())) is None
    for guess, target, pos in [
        ("сон","солнце","NOUN"), ("солнечный","луна","NOUN"),
        ("положение","предположение","NOUN"), ("полагаться","предположение","NOUN"),
        ("страна","странный","ADJ"), ("образ","образование","NOUN"),
        ("делить","определить","VERB"), ("собака","кошка","NOUN"),
    ]:
        assert engine.match(guess,MatchTarget("ru",target,target,pos,sense_ids=())) is None
    baseline=MatchingPolicy.load(ROOT/"config/matching-policies/baseline-v1.json")
    assert MatchEngine(graph,baseline).match("солнце",MatchTarget("ru","солнечный","солнечный","ADJ",sense_ids=())) is None
    policy=MatchingPolicy(overrides=(Override("ru","солнце","солнечный","deny","local correction"),))
    assert MatchEngine(graph,policy).match("солнце",MatchTarget("ru","солнечный","солнечный","ADJ",sense_ids=())) is None


def test_direct_derivation_agreement_requires_all_senses(graph):
    class SharedEdgeEngine(MatchEngine):
        # The real synthetic bow and onion senses have disjoint derivations.
        # Inject one common explicit endpoint to exercise agreement separately.
        def _direct_family_targets(self, ident, language):
            out = super()._direct_family_targets(ident,language)
            from censorly.matching.engine import Step
            return dict(out) | {("красивый","ADJ"): (self._sense("beautiful"),
                Step("derivation",ident,"beautiful","synthetic-agreement"))}
    target=MatchTarget("ru","лук","лук","NOUN",sense_ids=())
    engine=SharedEdgeEngine(graph)
    evidence=engine.match("красивый",target)
    assert evidence.kind=="derivation"
    assert "all compatible senses" in evidence.reason
    assert engine.match("лучник",target) is None
    assert engine.match("луковица",target) is None
