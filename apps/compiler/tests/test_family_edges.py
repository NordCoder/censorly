from types import SimpleNamespace
import sqlite3

from censorly.lexicon.family_edges import EdgeResearch, CROSS, WIKI_ANY, WIKI_RECIPROCAL
from censorly.lexicon.family_siblings import SiblingIndex
from censorly.lexicon.family_schema import SCHEMA
from censorly.lexicon.family_audit import UDER, MORPHY
from censorly.normalization import normalize
from test_family_siblings import fixture


class Evidence:
    def __init__(self,links=()):
        self.links=dict(links)

    def records(self,lemma,pos):
        return ((1,{word:[0] for word in self.links.get(lemma,())}),)


def test_quarantine_does_not_amplify_unknown_edges():
    with fixture() as db:
        research=EdgeResearch(SiblingIndex(db),Evidence())
        # коса -> косарь and коса -> косичка are witnessed in MorphyNet;
        # the lexical pair with косичка is also attested in UDer, but
        # its different native parent identity does not authorize union.
        # Add a deliberately unsupported edge to a fresh isolated node.
        db.execute("INSERT INTO lexemes(lemma,normalized,pos) VALUES (?,?,?)",("неведомый","неведомый","ADJ"))
        lexeme=db.execute("SELECT id FROM lexemes WHERE lemma='неведомый'").fetchone()[0]
        db.execute("INSERT INTO nodes VALUES (?,?,?,?)",(300,UDER,"300",lexeme))
        db.execute("INSERT INTO surface_forms VALUES (?,?,?)",("неведомый",lexeme,"lemma"))
        db.execute("INSERT INTO native_edges VALUES (?,?,?,?)",(UDER,2,300,"test:suffix"))
        research=EdgeResearch(SiblingIndex(db),Evidence())
        quarantine=research.projection("quarantine")
        supported=research.projection("supported_closure")
        assert "неведомый" in quarantine.surfaces("покупатель")
        assert "неведомый" not in supported.surfaces("покупатель")
        assert "неведомый" not in quarantine.surfaces("покупать")
        assert "покупатель" in quarantine.surfaces("покупать")
        assert research.report()["edge_support"]["unknown"]>0


def test_reciprocal_dictionary_support_is_stronger_than_single_link():
    with fixture() as db:
        research=EdgeResearch(SiblingIndex(db),Evidence([
            ("предмет",("предметный","покупка")),
            ("предметный",("предмет",)),
        ]))
        a,b,c=(research.node_index[i] for i in (9,10,3))
        assert research.flags(a,b)&WIKI_RECIPROCAL
        assert research.flags(a,c)&WIKI_ANY
        assert not research.flags(a,c)&WIKI_RECIPROCAL
        assert research.flags(research.node_index[1],research.node_index[2])&CROSS
        assert "покупка" in research.projection("supported_closure").surfaces("предмет")
        assert "покупка" not in research.projection("strong_closure").surfaces("предмет")
        assert "предметный" in research.projection("strong_closure").surfaces("предмет")


def test_rebuilt_control_and_independent_inflection(tmp_path):
    from test_family_builder import native, build
    from censorly.lexicon.family_builder import FamilyLexicon
    from censorly.lexicon.family_edges import compare_edges
    from censorly.lexicon.wiktionary_evidence import build_evidence, EvidenceStore, sha256_file, SOURCE_URL
    from censorly.matching.family import FamilyMatcher
    import json
    native_path=native(tmp_path)
    family=tmp_path/"family.sqlite"
    build(native_path,family)
    raw=tmp_path/"wiki.jsonl"
    raw.write_text(json.dumps({"lang_code":"ru","word":"пингвин","pos":"noun"},ensure_ascii=False)+"\n")
    evidence=tmp_path/"wiki.sqlite"
    build_evidence(raw,evidence,{"edition":"ruwiktionary","url":SOURCE_URL,"lineage":"ruwiktionary",
        "scope":"sample","approval":"research-only","version":"fixture","sha256":sha256_file(raw)})
    forms=lambda word:("пингвиновые",) if word=="пингвин" else ()
    data={"sample":[{"id":"a","guess":"пингвиновые","target":"пингвин","expected":True}]}
    with FamilyLexicon(family) as lex, EvidenceStore(evidence) as store:
        report=compare_edges(FamilyMatcher(lex,forms),lex,store,forms,data)
        for policy in report["policies"].values():
            assert policy["datasets"]["sample"]["matcher"]["positive_hits"]==1
