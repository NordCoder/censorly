from pathlib import Path
import sqlite3

import pytest

from censorly.lexicon.family_builder import build_family_db, FamilyLexicon
from censorly.lexicon.wordformation import import_wordformation
from censorly.lexicon.store import digest


def native(tmp_path):
    db = tmp_path/"native.sqlite"
    def row(ident,lemma,pos,parent="",kind=""):
        return "\t".join((ident,lemma+"#"+pos,lemma,pos,"","",parent,kind,"","{}"))
    inputs = {
        "uder":"\n".join([row("a","лук","NOUN"),row("b","лучник","NOUN","a","Type=Derivation"),
                          row("c","лук","NOUN"),row("d","луковица","NOUN","c","Type=Derivation"),
                          row("e","Ёлка","NOUN"),row("f","ёлочный","ADJ","e","Type=Derivation")]),
        "morphynet":"пингвин\tпингвиновый\tN\tJ\tовый\tsuffix",
    }
    for source,data in inputs.items():
        path = tmp_path/(source+".tsv")
        path.write_text(data+"\n",encoding="utf-8")
        import_wordformation(db,path,source=source,language="ru",expected_sha256=digest([path]))
    return db


def forms(lemma,pos):
    if lemma=="пингвиновый":
        return {lemma,"пингвиновые"},"anchored_suffix"
    return {lemma},"lemma_only"


def build(db,output,provider=forms):
    return build_family_db(db,output,form_provider=provider,morphology_versions={"test":"1"})


def test_build_is_deterministic_and_preserves_overlapping_homonyms(tmp_path):
    db = native(tmp_path)
    out = tmp_path/"family.sqlite"
    before = digest([db])
    first = build(db,out)
    with FamilyLexicon(out) as lex:
        l = lambda word:set(lex.families(word))
        assert l("лук") & l("лучник")
        assert l("лук") & l("луковица")
        assert not l("лучник") & l("луковица")
        assert l("пингвин") & l("пингвиновые")
        assert l("ЁЛКА") & l("ёлочный")
        assert not l("неизвестное")
        assert lex.db.execute("SELECT lemma FROM lexemes WHERE normalized='елка'").fetchone()[0]=="Ёлка"
        assert lex.db.execute("SELECT count(*) FROM nodes n JOIN lexemes l ON l.id=n.lexeme_id WHERE l.normalized='лук'").fetchone()[0]==2
        assert lex.db.execute("SELECT provenance FROM surface_forms WHERE surface='пингвиновые'").fetchone()[0]=="anchored_suffix"
        old = lex.families("лук")
    second = build(db,out)
    assert first["fingerprint"]==second["fingerprint"]
    with FamilyLexicon(out) as lex:
        assert lex.families("лук")==old
    assert digest([db])==before


def test_failed_build_preserves_existing_snapshot(tmp_path):
    db = native(tmp_path)
    out = tmp_path/"family.sqlite"
    build(db,out)
    old = digest([out])
    def fail(*args):
        raise ValueError("synthetic failure")
    with pytest.raises(ValueError,match="synthetic failure"):
        build(db,out,fail)
    assert digest([out])==old
    assert not list(tmp_path.glob(".family.sqlite.*"))
    with pytest.raises(ValueError):
        build(db,db)
    wrong = tmp_path/"other.sqlite"
    sqlite3.connect(wrong).close()
    with pytest.raises(ValueError):
        build(db,wrong)


def test_logical_fingerprint_includes_materialized_forms(tmp_path):
    db = native(tmp_path)
    first = build(db,tmp_path/"a.sqlite")
    second = build(db,tmp_path/"b.sqlite",lambda lemma,pos:({lemma},"lemma_only"))
    assert first["fingerprint"] != second["fingerprint"]
    with FamilyLexicon(tmp_path/"b.sqlite") as lex:
        assert not lex.families("пингвиновые")


def test_family_matcher_uses_surface_not_selected_pos_and_never_chains(tmp_path):
    from censorly.matching.family import FamilyMatcher
    from censorly.matching import MatchTarget
    db = native(tmp_path)
    out = tmp_path/"family.sqlite"
    build(db,out)
    with FamilyLexicon(out) as lex:
        matcher = FamilyMatcher(lex)
        target = lambda word: MatchTarget("ru",word,"bogus","X",("invented",))
        assert matcher.match("пингвин",target("пингвиновые"))
        assert matcher.match("пингвиновые",target("пингвин"))
        assert matcher.match("лучник",target("лук"))
        assert matcher.match("луковица",target("лук"))
        assert not matcher.match("луковица",target("лучник"))
        assert not matcher.match("invented",target("пингвин"))
        assert list(matcher.candidates(target("неизвестное")))==["неизвестное"]
        fallback = FamilyMatcher(lex,lambda _:("лук",))
        assert fallback.match("лук",target("неизвестное"))
        assert not fallback.match("лучник",target("неизвестное"))
        with pytest.raises(ValueError):
            matcher.require_language("en")


def test_family_compiler_keeps_v1_index_and_protects_title_hints(tmp_path):
    import json
    from censorly.articles import Article
    from censorly.compilation import compile_article, CompileOptions
    from censorly.matching.family import FamilyMatcher
    from censorly.morphology.model import Document, Token
    db = native(tmp_path)
    out = tmp_path/"family.sqlite"
    build(db,out)
    def analyzer(text,language,**kwargs):
        tokens=[]
        start=0
        for i,word in enumerate(text.split()):
            gap=" " if i<len(text.split())-1 else ""
            tokens.append(Token(i,word,"wrong","X","",{},start,start+len(word),0,gap,language,False))
            start+=len(word)+len(gap)
        return Document(language,"",tuple(tokens),{"synthetic":"1"})
    article = Article("ru","лучник","лук луковица пингвиновые неизвестное","synthetic",1,"CC0")
    schema = json.loads((Path(__file__).resolve().parents[3]/"contracts/puzzle.schema.json").read_text())
    with FamilyLexicon(out) as lex:
        artifact=compile_article(article,None,None,None,schema,options=CompileOptions(min_body_tokens=1),
                                 analyzer=analyzer,family_matcher=FamilyMatcher(lex))
        assert artifact["schemaVersion"]==1
        assert artifact["answerIndex"]["лучник"]==[0,1]
        assert artifact["answerIndex"]["лук"]==[0,1,2]
        assert artifact["answerIndex"]["луковица"]==[1,2]
        assert artifact["answerIndex"]["пингвин"]==[3]
        assert artifact["hintEligibleTokenIds"]==[3,4]
        meta=artifact["compilation"]
        assert meta["policyVersion"]==lex.metadata["policy"]
        assert meta["options"]["lexiconFingerprint"]==lex.metadata["fingerprint"]
        assert meta["contextModel"] is None
        assert meta["options"]["entity_aliases"] is False
