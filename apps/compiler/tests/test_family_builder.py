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
