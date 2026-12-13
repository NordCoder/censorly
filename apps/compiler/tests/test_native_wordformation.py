from pathlib import Path
import json

import pytest

from censorly.lexicon import Lexicon
from censorly.lexicon.store import digest
from censorly.lexicon.wordformation import import_wordformation, UDER
from censorly.matching import MatchTarget, MatchEngine
from censorly.matching.derivational import DerivationalMatcher
from censorly.compilation import compile_article, CompileOptions
from censorly.articles import Article
from censorly.morphology.model import Document, Token

ROOT=Path(__file__).resolve().parents[3]

def urow(ident,lemma,pos,parent="",kind=""):
    return "\t".join((ident,lemma+"#"+pos,lemma,pos,"","",parent,kind,"","{}"))

def put(tmp_path,source,language,text,db=None):
    path=tmp_path/(source+"-"+language+".tsv")
    path.write_text(text+"\n",encoding="utf-8")
    db=db or tmp_path/"native.sqlite"
    return db,import_wordformation(db,path,source=source,language=language,expected_sha256=digest([path]))

def target(lemma,pos,language="ru"):
    return MatchTarget(language,lemma,lemma,pos,sense_ids=())

def test_uder_native_ids_and_bounded_paths(tmp_path):
    d="Type=Derivation"
    db,report=put(tmp_path,"uder","ru","\n".join([
        urow("a","полагать","VERB"),
        urow("b","предполагать","VERB","a",d),
        urow("c","предположение","NOUN","b",d),
        urow("d","предположительный","ADJ","c",d),
        urow("e","полагание","NOUN","a",d),
        urow("x","лук","NOUN"),
        urow("y","лучник","NOUN","x",d),
        urow("z","лук","NOUN"),
        urow("w","луковица","NOUN","z",d),
        urow("h","пароход","NOUN","c","Type=Compound"),
    ]))
    assert report["nodes"]==10 and report["edges"]==6
    with Lexicon(db) as graph:
        assert graph.stats()["counts"]["senses"]==0
        engine=DerivationalMatcher(graph,max_depth=2)
        engine.require_language("ru")
        hit=engine.match("полагать",target("предположение","NOUN"))
        assert len(hit.path)==2 and hit.kind=="derivation"
        assert engine.match("предположение",target("полагать","VERB"))
        assert engine.match("предположительный",target("полагать","VERB")) is None
        assert engine.match("полагание",target("предполагать","VERB")) is None
        key=("полагание","NOUN",("up","down"))
        assert key not in engine.native_paths(UDER,"b",2)
        witness=engine.native_paths(UDER,"b",2,allow_shared_base=True)[key]
        assert [(step["from"],step["to"]) for step in witness]==[("b","a"),("a","e")]
        assert engine.native_paths(UDER,"a",2,max_states=0) is None
        assert engine.match("пароход",target("предположение","NOUN")) is None
        assert engine.match("лучник",target("лук","NOUN")) is None
        assert engine.match("луковица",target("лучник","NOUN")) is None
        assert DerivationalMatcher(graph,max_depth=1).match("полагать",target("предположение","NOUN")) is None

def test_morphynet_independent_sources_and_no_manual_rules(tmp_path):
    db,report=put(tmp_path,"morphynet","ru","солнце\tсолнечный\tN\tJ\tный\tsuffix\nсолнечный\tсолнечно\tJ\tR\tо\tsuffix\nсолнце\tсолнечный\tN\tJ\tный\tsuffix")
    assert report["unique_pairs"]==2
    put(tmp_path,"morphynet","en","write\twriter\tV\tN\ter\tsuffix",db)
    with Lexicon(db) as graph:
        engine=DerivationalMatcher(graph,lambda lang,lemma,pos: ("солнечными",) if lemma=="солнечный" else ())
        assert engine.match("солнечными",target("солнце","NOUN"))
        assert engine.match("солнце",target("солнечный","ADJ"))
        assert engine.match("солнечно",target("солнце","NOUN")) is None
        assert engine.match("полагать",target("предположение","NOUN")) is None
        assert engine.match("эпоха",target("век","NOUN")) is None
        assert engine.match("смерть",target("конец","NOUN")) is None
        assert engine.match("writer",target("write","VERB","en"))
        assert engine.match("writer",target("write","VERB","ru")) is None
        assert engine.match("солнечный",target("солнце","PROPN")) is None

def test_import_failure_and_duplicate_are_atomic(tmp_path):
    db,report=put(tmp_path,"morphynet","ru","солнце\tсолнечный\tN\tJ\tный\tsuffix")
    with pytest.raises(Exception):
        put(tmp_path,"morphynet","ru","солнце\tсолнышко\tN\tN\tышко\tsuffix",db)
    with Lexicon(db) as graph:
        assert DerivationalMatcher(graph).match("солнечный",target("солнце","NOUN"))
        assert DerivationalMatcher(graph).match("солнышко",target("солнце","NOUN")) is None

def test_compile_native_without_resolver(tmp_path):
    db,_=put(tmp_path,"morphynet","ru","солнце\tсолнечный\tN\tJ\tный\tsuffix")
    put(tmp_path,"morphynet","en","write\twriter\tV\tN\ter\tsuffix",db)
    article=Article("ru","солнце","солнечный свет","synthetic",1,"CC0")
    def analyzer(text,language,**kwargs):
        tokens=[]
        start=0
        for i,word in enumerate(text.split()):
            gap=" " if i<len(text.split())-1 else ""
            tokens.append(Token(i,word,word,"ADJ" if word=="солнечный" else "NOUN","",{},start,start+len(word),0,gap,language,False))
            start+=len(word)+len(gap)
        return Document(language,"",tuple(tokens),{"synthetic":"1"})
    with Lexicon(db) as graph:
        p=compile_article(article,graph,None,None,
            json.loads((ROOT/"contracts/puzzle.schema.json").read_text()),
            options=CompileOptions(min_body_tokens=1),analyzer=analyzer,
            derivation_matcher=DerivationalMatcher(graph))
        assert p["answerIndex"]["солнце"]==[0,1]
        assert p["answerIndex"]["солнечный"]==[0,1]
        assert p["compilation"]["policyVersion"]=="derivation-v3.1"
        assert p["compilation"]["contextModel"] is None
        assert [s["id"] for s in p["compilation"]["lexicalSources"]]==["morphynet-v1-ru"]
        assert not p["compilation"]["options"]["entity_aliases"]


def test_aspect_bridge_is_explicit_and_bounded(tmp_path):
    db,_=put(tmp_path,"morphynet","ru","\n".join([
        "полагать\tпредполагать\tV\tV\tпред\tprefix",
        "предположить\tпредположение\tV\tN\tение\tsuffix",
        "объяснить\tобъяснение\tV\tN\tение\tsuffix",
        "полагать\tполагаться\tV\tV\tся\tsuffix",
        "образ\tобразовать\tN\tV\tовать\tsuffix",
        "образовать\tобразование\tV\tN\tание\tsuffix",
    ]))
    header="Инфинитив;Совершенный вид;Пара аспектов"
    rows=[
        "предполагать;несовер.;предполагать/предположить",
        "предположить;совер.;предполагать/предположить",
        "объяснять;несовер.;объяснять/объяснить",
        "объяснить;совер.;объяснять/объяснить",
        "несвязанный;несовер.;несвязанный/предположить",
    ]
    put(tmp_path,"core-aspect","ru","\n".join([header,*rows]),db)
    with Lexicon(db) as graph:
        engine=DerivationalMatcher(graph)
        hit=engine.match("полагать",target("предположение","NOUN"))
        assert [s.kind for s in hit.path]==["derivation","aspect","derivation"]
        assert engine.match("предположение",target("полагать","VERB"))
        assert engine.match("объяснять",target("объяснение","NOUN"))
        assert engine.match("полагаться",target("предположение","NOUN")) is None
        assert engine.match("образ",target("образование","NOUN")) is None
        assert engine.match("несвязанный",target("предположить","VERB")) is None


def test_homonym_gate_accepts_only_intersection_or_independent_direct_evidence(tmp_path):
    d="Type=Derivation"
    db,_=put(tmp_path,"uder","ru","\n".join([
        urow("sun-a","солнце","NOUN"),
        urow("solar","солнечный","ADJ","sun-a",d),
        urow("sun-b","солнце","NOUN"),
        urow("bow","лук","NOUN"),
        urow("archer","лучник","NOUN","bow",d),
        urow("onion","лук","NOUN"),
        urow("bulb","луковица","NOUN","onion",d),
    ]))
    put(tmp_path,"morphynet","ru","\n".join([
        "солнце\tсолнечный\tN\tJ\tный\tsuffix",
        "солнце\tсолнышко\tN\tN\tышко\tsuffix",
        "лук\tлуковый\tN\tJ\tовый\tsuffix",
    ]),db)
    with Lexicon(db) as graph:
        engine=DerivationalMatcher(graph)
        assert engine.match("солнечный",target("солнце","NOUN"))
        assert engine.match("солнышко",target("солнце","NOUN")) is None
        assert engine.match("луковый",target("лук","NOUN")) is None
        assert engine.match("лучник",target("лук","NOUN")) is None
