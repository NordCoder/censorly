"""Complete compilation with real NLP models (dictionary fixture)."""
import importlib.util
import json
from pathlib import Path

import pytest

from censorly.articles import Article
from censorly.compilation import compile_article,CompileOptions
from censorly.disambiguation import ContextResolver
from censorly.lexicon import Lexicon,import_source
from censorly.matching import MatchEngine
from censorly.normalization import normalize

ROOT=Path(__file__).resolve().parents[3]
pytestmark=pytest.mark.nlp

@pytest.mark.parametrize("language,title,body,guess",[
    ("ru","Город","В городе и за городами проходят дороги. Люди живут в домах.","город"),
    ("en","Dog","The dog barked in the yard. A cat slept under the table.","dog"),
])
def test_real_models_compilation(tmp_path,language,title,body,guess):
    for package in ("spacy","ru_core_news_sm" if language=="ru" else "en_core_web_sm",
                    "pymorphy3" if language=="ru" else "lemminflect"):
        if importlib.util.find_spec(package) is None:
            pytest.skip(f"missing {package}")
    db=tmp_path/"lex.sqlite"
    import_source(db,"oewn-2024",ROOT/"datasets/fixtures/lexicon/oewn-synthetic.xml")
    schema=json.loads((ROOT/"contracts/puzzle.schema.json").read_text())
    with Lexicon(db) as graph:
        puzzle=compile_article(Article(language,title,body,"synthetic",1,"CC0"),
                               graph,MatchEngine(graph),ContextResolver(graph),schema,
                               options=CompileOptions(min_body_tokens=1))
        assert set(puzzle["titleTokenIds"])<=set(puzzle["answerIndex"][guess])
        assert all(t["id"] in puzzle["answerIndex"][normalize(t["text"])]
                   for t in puzzle["tokens"] if not t["initiallyVisible"])
