from types import SimpleNamespace
import pytest

from censorly.lexicon.rc6_dynamic import Sense, LexicalProfile, Target
from censorly.lexicon.rc62_classifier import (
    evidence_features, group_folds, decide, calibrate, training_weights,
    SOURCE_NAMES, SOURCE_FLAGS,
)

def profile(word,root,vec,links=()):
    return LexicalProfile(word,frozenset({word}),((root,.9),),
                          (Sense(1,word,frozenset(links),vec),),True)

def sources(tree=False):
    return {n:{f:f=="tree" and tree for f in SOURCE_FLAGS} for n in SOURCE_NAMES}

def test_no_semantic_only_candidate_and_source_tree_recovery():
    a=profile("медовый","мед",(1.,0.))
    b=profile("медный","медь",(1.,0.))
    t=Target(b.word,"",b,0)
    f,c=evidence_features(a,t,sources(),graph=False)
    assert f["sem_max"]==1. and not c
    assert evidence_features(a,t,sources(True),graph=False)[1]
    assert not any(isinstance(v,str) for v in f.values())

def test_lexical_and_context_features():
    a=profile("лучник","луч",(1.,0.))
    b=LexicalProfile("лук",frozenset({"лук"}),(("лук",.9),),(
        Sense(1,"weapon",frozenset({"лучник"}),(1.,0.)),
        Sense(2,"vegetable",frozenset(),(0.,1.))),True)
    f,c=evidence_features(a,Target("лук","vegetable",b,1),sources(),graph=True)
    assert c and f["sem_context_gap"]==-1.
    assert f["lex_wiki_link_either"]==1 and f["sem_context_link"]==0

def row(g,t,y,group,*,candidate=True,protected=False,static=False,pack="authored"):
    return dict(guess=g,target=t,expected=y,group=group,pack=pack,
                candidate=candidate,protected=protected,static=static)

def test_protected_and_candidate_gating():
    assert decide(row("a","b",True,"g",protected=True,candidate=False),0.,.9)
    assert not decide(row("a","b",False,"g",candidate=False),1.,.5)
    assert decide(row("a","b",True,"g",static=True),0.,.9,True)
    assert not decide(row("a","b",True,"g",static=True),0.,.9,False)

def test_calibration_budget_and_group_weights():
    r=[row("a","b",True,"g"),row("b","a",True,"g"),row("c","d",False,"h")]
    out=calibrate(r,[.8,.8,.6],True)
    assert out["calibration"]["fp"]==0 and out["calibration"]["tp"]==2
    assert training_weights(r)==[.5,.5,1.]

def test_folds_keep_variants_and_reversed_pairs_together():
    class Analyzer:
        def parse(self,w):
            return [SimpleNamespace(is_known=True,normal_form=w.rstrip("1"))]
    morph=SimpleNamespace(analyzer=Analyzer())
    rows=[row("а","б",True,"one"),row("б","а1",True,"two")]
    rows.extend(row(chr(1075+i),chr(1090+i),bool(i%2),str(i)) for i in range(8))
    f,info,_=group_folds(rows,morph)
    assert f[0]==f[1]
    assert len(set(f))==5 and info["largest_component"]>=2
