from dataclasses import replace
from pathlib import Path

import pytest

from censorly.disambiguation import ContextResolver, ResolverPolicy, resolve_document
from censorly.disambiguation.embeddings import VectorCache
from censorly.lexicon import Lexicon, import_source
from censorly.matching import MatchEngine, MatchTarget
from censorly.morphology.model import Document, Token

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/lexicon/oewn-synthetic.xml"


@pytest.fixture
def graph(tmp_path):
    db = tmp_path / "lexical.sqlite"
    import_source(db, "oewn-2024", EN)
    with Lexicon(db) as value:
        yield value


def bow():
    return MatchTarget("en","bow","bow","NOUN")


def test_lesk_resolves_distinct_occurrences(graph):
    resolver = ContextResolver(graph)
    weapon = resolver.resolve(bow(), "A weapon with a string")
    knot = resolver.resolve(bow(), "A decorative knot")
    assert weapon.method == knot.method == "lesk"
    assert weapon.sense_ids == ("oewn-2024:bow-weapon",)
    assert knot.sense_ids == ("oewn-2024:bow-knot",)


def test_tie_unknown_and_unambiguous(graph):
    resolver = ContextResolver(graph)
    assert resolver.resolve(bow(), "bow").sense_ids == ()
    assert resolver.resolve(bow(), "weapon and decorative knot string").method == "abstain"
    assert resolver.resolve(bow(), "He saw it yesterday").method == "abstain"
    assert resolver.resolve(MatchTarget("en","bow","bow","VERB"), "bow").method == "none"
    assert resolver.resolve(MatchTarget("en","dog","dog","NOUN"), "").method == "unambiguous"


class FakeEncoder:
    fingerprint = "fake-model-1"
    dimension = 2
    def __init__(self, tie=False):
        self.calls = []
        self.tie = tie

    def encode(self, texts, *, role):
        self.calls.append((role, list(texts)))
        if role == "query":
            return [(1, 0) for _ in texts]
        return [(1, 0) if self.tie or "weapon" in t else (0, 1) for t in texts]


def test_encoder_fallback_and_cache(graph, tmp_path):
    encoder = FakeEncoder()
    path = tmp_path / "vectors.sqlite"
    with VectorCache(path) as cache:
        resolver = ContextResolver(graph, encoder=encoder, cache=cache)
        result = resolver.resolve(bow(), "He aimed carefully.")
        assert result.method == "e5"
        assert result.sense_ids == ("oewn-2024:bow-weapon",)
        assert [x[0] for x in encoder.calls] == ["query", "passage"]
    with VectorCache(path) as cache:
        resolver = ContextResolver(graph, encoder=encoder, cache=cache)
        assert resolver.resolve(bow(), "He aimed carefully.") == result
        assert [x[0] for x in encoder.calls] == ["query", "passage", "query"]
        encoder.fingerprint = "different-model"
        resolver.resolve(bow(), "He aimed carefully.")
        assert encoder.calls[-1][0] == "passage"


def test_encoder_tie_abstains_and_keeps_exact(graph):
    resolver = ContextResolver(graph, encoder=FakeEncoder(tie=True))
    result = resolver.resolve(bow(), "He aimed carefully.")
    assert result.method == "abstain"
    assert not result.sense_ids
    target = replace(bow(), sense_ids=result.sense_ids)
    assert MatchEngine(graph).match("bow", target).kind == "exact"


def test_context_is_per_token_and_sentence(graph):
    specs = [("weapon",0),("string",0),("bow",0),("decorative",1),("knot",1),("bow",1)]
    tokens = tuple(Token(i,text,text,"NOUN","",{},i*10,i*10+len(text),sid," ","en",False)
                   for i,(text,sid) in enumerate(specs))
    doc = Document("en","",tokens)
    result = {t.token_id:t for t in resolve_document(doc, ContextResolver(graph))}
    assert result[2].target.sense_ids == ("oewn-2024:bow-weapon",)
    assert result[5].target.sense_ids == ("oewn-2024:bow-knot",)


def test_cache_dedup_and_changed_passages(tmp_path):
    encoder = FakeEncoder()
    with VectorCache(tmp_path / "vectors.sqlite") as cache:
        assert cache.passages(encoder, ["weapon","weapon"]) == [(1,0),(1,0)]
        assert encoder.calls[-1] == ("passage", ["weapon"])
        cache.passages(encoder, ["weapon","new"])
        assert encoder.calls[-1] == ("passage", ["new"])


def test_invalid_policy():
    with pytest.raises(ValueError):
        ResolverPolicy(e5_min_margin=0)
    with pytest.raises(ValueError):
        ResolverPolicy(e5_min_score=float("nan"))


def test_bad_encoder_fails_closed(graph):
    class Bad(FakeEncoder):
        def encode(self,texts,*,role):
            return [(float("nan"),0) for _ in texts]
    with pytest.raises(ValueError,match="invalid embedding"):
        ContextResolver(graph,encoder=Bad()).resolve(bow(),"He aimed carefully.")
