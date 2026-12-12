# Morphology / stage 03

The offline compiler uses spaCy small RU/EN models for contextual POS,
lemmatization, sentence boundaries and tokenization. Python code point
offsets and original whitespace are retained (including leading whitespace
in the intermediate document). No NLP runs in the game server.

Install dependencies and exact model versions:

```sh
python -m pip install -e './apps/compiler[dev,nlp]'
python -m pip install https://github.com/explosion/spacy-models/releases/download/ru_core_news_sm-3.8.0/ru_core_news_sm-3.8.0-py3-none-any.whl https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
censorly analyze --lang ru --text 'В городе и за городами.'
censorly analyze --lang en --text 'The cities were growing.' --masked-only
censorly forms --lang ru --pos NOUN город
censorly forms --lang en --pos VERB go
```

Visibility defaults: ADP, CCONJ, SCONJ, PART, PRON, DET, INTJ, AUX,
punctuation and individual ASCII digits. Multi-digit numbers hidden.
Content words and unknown POS hidden. Configure --visible-pos, --no-endings,
--no-postfixes. Use --file for longer documents. CLI JSON contains PRIVATE
raw text and forms; only --masked-only prints a mask.

Russian inflection uses known pymorphy3 parses compatible with the
contextual lemma/POS. English uses LemmInflect. These are form candidates,
not semantic relations. Unrecognized or foreign tokens retain exact form.
Mixed-language POS is not yet resolved by a second contextual pipeline.

Russian ending hints default to an intersection of dictionary paradigm
suffixes with a grammatical ending inventory. This is intentionally
conservative and is not full morpheme segmentation: ambiguous, unknown or
inconsistent analyses hide the ending. Some irregular, compound and short
forms are not covered. English hints are orthographic inflection rules
conditioned on POS/tag and lemma (irregular stem changes may have no hint).
No entire hidden token can be exposed by ranges.

Optional local Slovorez integration:
```sh
python -m pip install -e './apps/compiler[morphemes]'
censorly analyze --lang ru --text 'В городе.' --slovorez-model /path/to/local/model
```
The adapter uses the documented Slovorez 0.1.0 API, checks token alignment,
and applies a provisional confidence threshold of 0.85. It does not
download weights automatically. Default backend remains dictionary-based.
The adapter is tested against synthetic predictions; real weights and
quality benchmarking are separate prerequisites before enabling by default.

NLP dependencies are optional so the standard compiler contract and lexical
tests do not require model downloads. The morphology smoke workflow installs
real models and checks end-to-end masks, forms and context. The curated
quality benchmark and versioned visibility tuning belong to stage 06.

Sources: https://spacy.io/models/ru/ and https://spacy.io/models/en/;
https://pymorphy3.readthedocs.io/; https://lemminflect.readthedocs.io/;
https://heysonanderson.github.io/slovorez/. Check model and dictionary data
licenses independently before redistribution. No model weights are committed.
