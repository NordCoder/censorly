from pathlib import Path
from dataclasses import replace

import pytest

from censorly.disambiguation.resolver import Resolution, SenseScore
from censorly.lexicon import Lexicon, import_source
from censorly.matching import MatchEngine, MatchTarget, MatchingPolicy
from censorly.matching.contextual import ContextualMatcher, ContrastPolicy
from censorly.matching.policy import Override
from censorly.quality.diagnostics import inspect_guess
from censorly.lexicon.store import connect

ROOT = Path(__file__).resolve().parents[3]
EN = ROOT / "datasets/fixtures/lexicon/oewn-synthetic.xml"


@pytest.fixture
def graph(tmp_path):
    path = tmp_path / "lex.sqlite"
    import_source(path,"oewn-2024",EN)
    db = connect(path,create=True)
    with db:
        # Distinct homonym senses. Both have a direct documented synonym
        # "curve"; only one has a specific synonym "weapon".
        for external,lemma in [("curve-w","curve"),("curve-k","curve"),("weapon-w","weapon")]:
            db.execute("INSERT INTO lexemes(language,lemma,normalized,pos) VALUES ('en',?,?,'NOUN') ON CONFLICT DO NOTHING",(lemma,lemma))
            ident=db.execute("SELECT id FROM lexemes WHERE language='en' AND lemma=?",(lemma,)).fetchone()[0]
            synset="knot-set" if external.endswith("-k") else "bow-set"
            db.execute("INSERT INTO senses VALUES (?,?,?,?,?)",(
                "test:"+external,"oewn-2024",external,ident,"oewn-2024:"+synset))
    db.close()
    with Lexicon(path) as value:
        yield value


def target():
    return MatchTarget("en","bow","bow","NOUN")


def abstain(a=None,b=None):
    return Resolution((),"abstain","test",(
        SenseScore("oewn-2024:bow-set",("oewn-2024:bow-weapon",),0,(),a),
        SenseScore("oewn-2024:knot-set",("oewn-2024:bow-knot",),0,(),b)))


def test_all_senses_agree_without_embeddings(graph):
    engine=MatchEngine(graph)
    alternative=ContextualMatcher(engine)
    assert engine.match("curve",replace(target(),sense_ids=())) is None
    assert alternative.match("curve",target(),abstain()).reason.startswith("answer supported")
    assert alternative.match("weapon",target(),abstain()) is None
    assert alternative.match("cat",target(),abstain()) is None


def test_contrast_requires_complete_and_separated_scores(graph):
    alternative=ContextualMatcher(MatchEngine(graph))
    assert alternative.match("weapon",target(),abstain(.84,.81))
    assert alternative.match("weapon",target(),abstain(.84,.83)) is None
    assert alternative.match("weapon",target(),abstain(.84,None)) is None
    assert alternative.match("weapon",target(),abstain(.81,.85)) is None
    assert alternative.match("weapon",target(),abstain(.79,.70)) is None


def test_does_not_override_resolved_meaning_or_denials(graph):
    policy=MatchingPolicy(overrides=(Override("en","curve","bow","deny","test"),))
    alternative=ContextualMatcher(MatchEngine(graph,policy))
    assert alternative.match("curve",target(),abstain(.85,.80)) is None
    assert alternative.match("weapon",target(),Resolution(("oewn-2024:bow-knot",),"lesk","test")) is None
    assert alternative.match("bow",target(),abstain()).kind=="exact"


def test_coverage_diagnostics(graph):
    engine=MatchEngine(graph)
    info=inspect_guess(engine,target(),"weapon")
    assert info["candidate_synsets"]==2
    assert info["available_pos"]==["NOUN"]
    assert len(info["supported_synsets"])==1
    assert inspect_guess(engine,target(),"cat")["supported_synsets"]==[]
