# Context engine / stage 05

WSD (word sense disambiguation) selects existing dictionary senses for
each hidden occurrence. It cannot authorize synonyms or associations
on its own. Matching receives explicit sense IDs, or an empty tuple
when uncertain. Exact and validated morphological forms remain available.

The cascade is:
1. Filter by language, contextual lemma and POS. One compatible synset
   can be selected without scoring.
2. Extended Lesk: overlap between sentence/window words and lemmas,
   definitions, labels, synonym members, and bounded outgoing hypernyms
   or cross-POS synonyms. Shared evidence is downweighted; the focus
   word and its forms are removed. A minimum of two distinctive hits and
   a margin of 1.0 are provisional requirements.
3. Optional multilingual-e5-small: query/passage prefixes, local ONNX
   CPU inference, attention-mask mean pooling, 384-dimensional unit
   vectors. Only known candidate descriptions are compared. Minimum
   cosine 0.80 and margin 0.035 are provisional, not probabilities.
   Ties, weak scores, missing informative descriptions or lack of
   context cause abstention. Errors in configured model or cache fail
   compilation instead of silently publishing unreliable data.

Context is restricted to the same sentence and a 24-token radius, with
the focus occurrence bracketed. No lemma-global sense assignment.
The profile cache stores float32 vectors in a separate SQLite database;
keys include model/tokenizer SHA-256, runtime versions, max length,
pooling implementation version, and passage text hash. No hidden
article context is persisted in the cache. Precomputation is optional
and resumable; on-demand caching works without a full language precompute.
Do not pass the lexical DB itself as the cache. Model assets are not in Git.

## Offline use

```sh
python -m pip install -e './apps/compiler[dev,nlp,context]'
# Install spaCy models as documented in morphology.md.
mkdir -p data/models/e5
base=https://huggingface.co/intfloat/multilingual-e5-small/resolve/fd1525a9fd15316a2d503bf26ab031a61d056e98/onnx
curl -fL "$base/model.onnx" -o data/models/e5/model.onnx
curl -fL "$base/tokenizer.json" -o data/models/e5/tokenizer.json

censorly resolve --lang ru --db data/lexicons/lexical.sqlite --text 'Охотник натянул тетиву лука.'
censorly resolve --lang en --db data/lexicons/lexical.sqlite --text 'He aimed the bow at the target.' --e5-model data/models/e5 --cache data/lexicons/e5.sqlite
censorly precompute-embeddings --lang en --db data/lexicons/lexical.sqlite --e5-model data/models/e5 --cache data/lexicons/e5.sqlite --limit 1000
```

Source: https://huggingface.co/intfloat/multilingual-e5-small (MIT).
This stage uses the official unquantized ONNX artifact (about 470 MB);
a compatible quantized export can replace it only after benchmarking.
No PyTorch, external inference service or runtime GPU dependency.
Model revision is pinned for the smoke workflow; runtime fingerprints
verify identity of local assets for cache isolation, not authenticity.
The English/Russian encoder smoke verifies relative ranking on clear
examples. It is not representative WSD accuracy. Stage 06 must calibrate
thresholds and measure precision, coverage and abstention on held-out
examples. Full RuWordNet import remains an external prerequisite.
