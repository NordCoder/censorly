from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import re

import pytest

from censorly.articles import Article,fetch_article
from censorly.articles.wikipedia import extract_lead
from censorly.compilation import compile_article,CompileOptions
from censorly.compilation.commands import write_json
from censorly.disambiguation import ContextResolver
from censorly.lexicon import Lexicon,import_source
from censorly.matching import MatchEngine
from censorly.matching.aliases import import_aliases
from censorly.morphology.model import Document,Token
from censorly.normalization import normalize
from censorly.validation import validate_puzzle

ROOT=Path(__file__).resolve().parents[3]
SCHEMA=json.loads((ROOT/"contracts/puzzle.schema.json").read_text())


def test_lead_extraction_and_revision():
    html='<div class="mw-parser-output"><table><tr><td><p>Ignore table</p></td></tr></table><p>A <b>dog</b><sup class="reference">[1]</sup> is an animal.</p><div class="hatnote"><p>Ignore note</p></div><p>Second paragraph &amp; text.</p></div>'
    assert extract_lead(html)=="A dog is an animal.\n\nSecond paragraph & text."
    def opener(request,timeout):
        assert "oldid=123" in request.full_url
        assert request.get_header("User-agent")
        return BytesIO(json.dumps({"parse":{"title":"Dog","revid":123,"ns":0,"text":html}}).encode())
    article=fetch_article("en",revision_id=123,user_agent="CensorlyTest/1.0 (contact@example.com)",opener=opener)
    assert article.revision_id==123 and article.url.endswith("oldid=123")
    assert article.body.startswith("A dog")


def test_bad_article_and_disambiguation():
    def opener(request,timeout):
        return BytesIO(b'{"parse":{"title":"Bow","revid":1,"properties":[{"name":"disambiguation"}],"text":"<p>Text.</p>"}}')
    with pytest.raises(ValueError,match="disambiguation"):
        fetch_article("en",title="Bow",user_agent="CensorlyTest/1.0 (contact@example.com)",opener=opener)
    with pytest.raises(ValueError):
        Article("en"," Dog","Body","synthetic",1,"CC0")


def analyzer(text,language,**kwargs):
    matches=list(re.finditer(r"\w+|[^\w\s]",text))
    tokens=[]
    for i,m in enumerate(matches):
        word=m.group()
        visible=word.lower() in {"the","a","and","is","of"} or not word.isalnum()
        pos="DET" if visible else "NOUN"
        tokens.append(Token(i,word,word.lower(),pos,"",{},m.start(),m.end(),0,
                     text[m.end():matches[i+1].start() if i+1<len(matches) else len(text)],
                     language,visible,forms=(normalize(word),)))
    return Document(language,"",tuple(tokens),{"synthetic":"1"})


def test_compile_deterministic_exact_synonym_and_entity_span(tmp_path):
    db=tmp_path/"lex.sqlite"
    import_source(db,"oewn-2024",ROOT/"datasets/fixtures/lexicon/oewn-synthetic.xml")
    import_aliases(db,ROOT/"config/aliases/en-v1.json")
    article=Article("en","Dog","A dog and a cat. United States of America. States alone.","synthetic",1,"CC0")
    with Lexicon(db) as graph:
        engine=MatchEngine(graph)
        resolver=ContextResolver(graph)
        kwargs=dict(options=CompileOptions(min_body_tokens=1),analyzer=analyzer)
        puzzle=compile_article(article,graph,engine,resolver,SCHEMA,**kwargs)
        assert puzzle==compile_article(article,graph,engine,resolver,SCHEMA,**kwargs)
        assert puzzle["titleTokenIds"]==[0]
        assert puzzle["answerIndex"]["dog"]==[0,2]
        assert puzzle["answerIndex"]["hound"]==[0,2]
        assert 0 not in puzzle["answerIndex"]["cat"]
        aliases=puzzle["answerIndex"]["usa"]
        assert [puzzle["tokens"][i]["text"] for i in aliases]==["United","States","America"]
        assert 0 not in puzzle["hintEligibleTokenIds"]
        damaged=deepcopy(puzzle)
        damaged["compilation"]["sourceTextSha256"]="0"*64
        with pytest.raises(ValueError,match="checksum mismatch"):
            validate_puzzle(damaged,SCHEMA)
        damaged=deepcopy(puzzle)
        damaged["answerIndex"]["dog"].append(1)
        with pytest.raises(ValueError,match="already visible"):
            validate_puzzle(damaged,SCHEMA)
        assert "".join(t["text"]+t["whitespaceAfter"] for t in puzzle["tokens"])==article.title+"\n\n"+article.body
        with pytest.raises(ValueError,match="posting limit"):
            compile_article(article,graph,engine,resolver,SCHEMA,options=CompileOptions(min_body_tokens=1,max_postings=1),analyzer=analyzer)


def test_no_overwrite(tmp_path):
    path=tmp_path/"puzzle.json"
    assert len(write_json(path,{"a":1}))==64
    with pytest.raises(FileExistsError):
        write_json(path,{"a":2})
    assert json.loads(path.read_text())=={"a":1}


def test_section_extraction_and_title_visibility(tmp_path):
    from dataclasses import replace
    from censorly.articles.wikipedia import extract_article
    from censorly.lexicon.wordformation import import_wordformation
    from censorly.lexicon.store import digest
    from censorly.matching.derivational import DerivationalMatcher

    html=('<p>Великие открытия.</p><div class="mw-heading mw-heading2"><h2>История'
          '<span class="mw-editsection">редактировать</span></h2></div>'
          '<h3>Начало эпохи</h3><p>Великие путешествия.</p>'
          '<h2>Примечания</h2><p>Не включать.</p>')
    body,headings=extract_article(html)
    assert body=="Великие открытия.\n\nИстория\n\nНачало эпохи\n\nВеликие путешествия."
    assert [(body[h["start"]:h["end"]],h["level"]) for h in headings]==[("История",2),("Начало эпохи",3)]
    limited,hs=extract_article(html,max_words=2)
    assert limited=="Великие открытия." and not hs
    article=Article("ru","Великие открытия",body,"synthetic",1,"CC0",headings=headings)
    path=tmp_path/"words.tsv"
    path.write_text("история\tисторический\tN\tJ\tический\tsuffix\n",encoding="utf-8")
    db=tmp_path/"graph.sqlite"
    import_wordformation(db,path,source="morphynet",language="ru",expected_sha256=digest([path]))
    def inconsistent(text,language,**kwargs):
        doc=analyzer(text,language,**kwargs)
        return replace(doc,tokens=tuple(replace(t,initially_visible=True,pos="DET")
            if text==body and t.text=="Великие" else t for t in doc.tokens))
    with Lexicon(db) as graph:
        puzzle=compile_article(article,graph,None,None,SCHEMA,analyzer=inconsistent,
              options=CompileOptions(min_body_tokens=1),derivation_matcher=DerivationalMatcher(graph))
    occurrences=[t["id"] for t in puzzle["tokens"] if t["text"]=="Великие"]
    assert len(occurrences)==3
    assert all(not puzzle["tokens"][i]["initiallyVisible"] for i in occurrences)
    assert puzzle["answerIndex"]["великие"]==occurrences
    assert len(puzzle["sections"])==2
    for section,h in zip(puzzle["sections"],headings):
        start,end=section["startTokenId"],section["endTokenId"]
        actual="".join(t["text"]+t["whitespaceAfter"] for t in puzzle["tokens"][start:end]).strip()
        assert actual==body[h["start"]:h["end"]]
    broken=deepcopy(puzzle)
    broken["sections"][0]["startTokenId"]=1
    with pytest.raises(ValueError):
        validate_puzzle(broken,SCHEMA)


def test_publication_budget_checks_actual_bytes_and_logical_postings():
    from censorly.compilation.publication import check_budget, SITES_MAX_BYTES
    check_budget(b"x"*SITES_MAX_BYTES,1_000_000,"sites")
    with pytest.raises(ValueError,match="byte limit"):
        check_budget(b"x"*(SITES_MAX_BYTES+1),1,"sites")
    with pytest.raises(ValueError,match="logical posting"):
        check_budget(b"x",1_000_001,"sites")
    check_budget(b"x",1_000_001,"go")


def test_stage_outputs_publishes_only_after_all_articles_are_ready(tmp_path):
    from censorly.compilation.publication import stage_outputs
    outputs=[tmp_path/"a.json",tmp_path/"b.json"]
    with pytest.raises(ValueError,match="second article"):
        with stage_outputs(outputs) as staged:
            write_json(staged[0],{"a":1})
            assert not any(p.exists() for p in outputs)
            raise ValueError("second article failed")
    assert not list(tmp_path.iterdir())
    with stage_outputs(outputs) as staged:
        write_json(staged[0],{"a":1})
        write_json(staged[1],{"b":2})
        assert not any(p.exists() for p in outputs)
    assert [json.loads(p.read_text()) for p in outputs]==[{"a":1},{"b":2}]


def test_stage_outputs_preserves_concurrent_publication(tmp_path):
    from censorly.compilation.publication import stage_outputs
    outputs=[tmp_path/"a.json",tmp_path/"b.json"]
    with pytest.raises(FileExistsError):
        with stage_outputs(outputs) as staged:
            write_json(staged[0],{"a":1})
            write_json(staged[1],{"b":2})
            write_json(outputs[1],{"other":True})
    assert not outputs[0].exists()
    assert json.loads(outputs[1].read_text())=={"other":True}
    assert sorted(p.name for p in tmp_path.iterdir())==["b.json"]
