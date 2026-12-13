from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS

from censorly.disambiguation.lemma_terms import LemmaTerms
from censorly.disambiguation import ContextResolver
from censorly.lexicon import Lexicon,import_source
from censorly.matching import MatchTarget

ROOT=Path(__file__).resolve().parents[3]

class FakeNLP:
    lang="en"
    pipe_names=["parser","ner","lemmatizer"]
    calls=0
    def select_pipes(self,*,disable):
        assert disable==["parser","ner"]
        return nullcontext()
    def __call__(self,text):
        self.calls+=1
        return [NS(lemma_={"weapons":"weapon","strings":"string","knots":"knot"}.get(w,w),
                   text=w,is_space=False,is_punct=False) for w in text.lower().split()]

def test_terms_are_canonical_and_cached():
    nlp=FakeNLP()
    expander=LemmaTerms(nlp,"en")
    assert expander("weapons strings")==frozenset({"weapon","string"})
    assert expander("weapons strings")==frozenset({"weapon","string"})
    assert nlp.calls==1

def test_gloss_lemmas_help_without_double_counting(tmp_path):
    source=ROOT/"datasets/fixtures/lexicon/oewn-synthetic.xml"
    xml=tmp_path/"fixture.xml"
    xml.write_text(source.read_text().replace("A weapon with a string","Weapons with strings"))
    db=tmp_path/"lex.sqlite"
    import_source(db,"oewn-2024",xml)
    target=MatchTarget("en","bow","bow","NOUN")
    with Lexicon(db) as graph:
        assert ContextResolver(graph).resolve(target,"weapon string",context_lemmas=("weapon","string")).method=="abstain"
        resolver=ContextResolver(graph,term_expander=LemmaTerms(FakeNLP(),"en"))
        assert resolver.resolve(target,"weapon string",context_lemmas=("weapon","string")).sense_ids==("oewn-2024:bow-weapon",)
        assert resolver.resolve(target,"weapon weapons",context_lemmas=("weapon","weapon")).method=="abstain"
