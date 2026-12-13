from pathlib import Path
import runpy

from censorly.lexicon.rc6_dynamic import (
    Sense, LexicalProfile, Target, relation, context_choice, HybridIndex,
    HybridMatcher, StaticIndex,
)

ROOT=Path(__file__).resolve().parents[3]

def profile(word,root,vec,links=()):
    senses=() if vec is None else (Sense(1,word,frozenset(links),vec),)
    return LexicalProfile(word,frozenset({word}),((root,.95),),senses,True)

def test_homonym_context_isolation_and_exact_precedence():
    bow=Sense(1,"weapon",frozenset({"лучник"}),(1.,0.))
    plant=Sense(2,"vegetable",frozenset({"луковица"}),(0.,1.))
    target=LexicalProfile("лук",frozenset({"лук"}),(("лук",.9),),(bow,plant),True)
    archer=profile("лучник","луч",(1.,0.))
    assert context_choice(target.senses,(1.,0.))==0
    assert context_choice(target.senses,(0.,1.))==1
    assert context_choice(target.senses,None) is None
    assert relation(archer,Target("лук","weapon",target,0),graph=True).accepted
    result=relation(archer,Target("лук","vegetable",target,1),graph=True)
    assert not result.accepted and result.reason=="context_sense_veto"
    assert relation(archer,Target("лук","vegetable",target,1),exact=True).accepted
    assert relation(archer,Target("лук","vegetable",target,1),inflection=True).accepted

def test_missing_gloss_abstention_and_graph_fallback():
    a=profile("корень","кор",None)
    b=profile("коренной","кор",(1.,0.))
    t=Target(b.word,"",b,0)
    assert not relation(a,t).accepted
    assert relation(a,t,graph=True).accepted

def test_semantic_similarity_alone_never_generates_candidate():
    a=profile("a","one",(1.,0.))
    b=profile("b","two",(1.,0.))
    assert not relation(a,Target("b","",b,0)).accepted
    assert relation(a,Target("b","",b,0),graph=True).accepted

class FakeProfiles:
    def __init__(self):
        bow=Sense(1,"weapon",frozenset({"лучник"}),(1.,0.))
        plant=Sense(2,"vegetable",frozenset({"луковица"}),(0.,1.))
        self.ps={
            "лук":LexicalProfile("лук",frozenset({"лук"}),(("лук",.9),),(bow,plant),True),
            "лучник":profile("лучник","луч",(1.,0.)),
            "луковица":profile("луковица","лук",(0.,1.)),
            "луки":profile("луки","лук",(0.,1.)),
        }
    def profile(self,word):
        return self.ps[word]
    def prepare(self,items):
        return {(w,c):Target(w,c,self.ps[w],0 if c=="weapon" else 1)
                for w,c in items}

class FakeLexicon:
    def __init__(self):
        self.calls=0
    def family_surfaces(self,word):
        self.calls+=1
        return ("лук",) if word in ("лучник","луковица") else ()

class FakeMorph:
    def known_surface_forms(self,word):
        return (word,"луки") if word=="лук" else (word,)

def test_index_is_lazy_and_preserves_context_positions_and_cache():
    lex=FakeLexicon()
    matcher=HybridMatcher(lex,FakeMorph(),FakeProfiles())
    items=[("лук","weapon"),("лук","vegetable"),("лук","weapon")]
    idx=HybridIndex(items,matcher)
    assert lex.calls==0
    assert idx.query("лучник")== (0,2)
    assert idx.query("луковица")== (1,)
    assert idx.query("луки")== (0,1,2)
    assert idx.query("лук")== (0,1,2)
    misses=idx.stats["cache_misses"]
    assert idx.query("лучник")== (0,2)
    assert idx.stats["cache_misses"]==misses
    for guess in ("лучник","луковица","луки","лук"):
        assert idx.query(guess)==tuple(i for i,k in enumerate(items)
                                     if matcher.pair(guess,idx.targets[k]).accepted)

def test_static_index_precomputes_same_spelling_all_occurrences():
    class M:
        def candidates(self,target):
            return {"лук":None,"лучник":None,"луковица":None}
    idx=StaticIndex([("лук","weapon"),("лук","vegetable")],M())
    assert idx.query("лучник")== (0,1)
    assert idx.query("лук")== (0,1)
    assert idx.query("неизвестно")==()

def test_generator_excludes_conflicting_labels_and_deduplicates():
    ns=runpy.run_path(str(ROOT/"scripts/generate-rc6-workload.py"))
    g=ns["Generator"](None)
    g.add("a","ёлка","ель",True,"tree")
    g.add("a","елка","ель",False,"tree")
    g.add("a","мёд","медовый",True,"honey")
    g.add("a","мед","медовый",True,"honey")
    rows=g.finish()
    assert len(rows)==1 and rows[0]["guess"]=="мёд"
