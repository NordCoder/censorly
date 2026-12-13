# Native derivational matcher v3.1

The default compiler CLI now uses the independent derivational graph. No
RuWordNet, WordNet, WSD, E5, manual positive pairs, synonym edges or aliases
are used in this mode. The former semantic pipeline remains available only
via an explicit --matching-mode semantic-legacy flag; its existing tests
and data are retained for future research, not used in v3.

## Source layout

Native source-specific lexeme IDs and typed direct edges are stored in
SQLite tables derivation_nodes and derivation_edges. Import works on an
empty database; an existing semantic database may coexist but is unnecessary.
No semantic sense alignment, no monosemy requirement. Sources and SHA-256
are recorded in the existing provenance table. Never join graphs on normalized
spelling to create transitive paths.

- DerivBase.Ru / UDer 1.1, Apache-2.0: pinned URL and checksum in
  lexicon/derivbase.py. Retain all native nodes and supported primary
  derivation edges. Exclude compound and unsupported relation types.
- MorphyNet, CC BY-SA 3.0: RU and EN derivational TSV, pinned Git revision
  378144f64df58c78db5245af19d16a511ccecf3a. Upstream README documents source
  and license. Preserve attribution and comply with share-alike terms.
  Its source data lacks homonym IDs, so admit direct edges only.

Rules: exact/inflection first, direct source edges in either direction,
one UDer step by default. An optional depth-two experiment follows an ancestor or descendant chain.
No sibling traversal, family closure, stem similarity or arbitrary cross-source chaining.
When multiple native IDs match lemma/POS, intersect their reachable endpoints.
This protects identified homonyms; unmarked homonyms and automatically
generated lexical errors remain possible. Prefix derivation can change
meaning. Do not equate morphological relatedness with synonymy.

## Reproducible build

```sh
python -m pip install -e './apps/compiler[dev,nlp]'
mkdir -p data/wordformation
rev=378144f64df58c78db5245af19d16a511ccecf3a
curl -fL "https://raw.githubusercontent.com/kbatsuren/MorphyNet/$rev/rus/rus.derivational.v1.tsv" -o data/wordformation/ru.tsv
test "$(git hash-object data/wordformation/ru.tsv)" = ee28df36c7909bafb2f5bf914f99a919421a489b
censorly import-wordformation --db data/wordformation/native.sqlite --source morphynet --lang ru --input data/wordformation/ru.tsv --sha256 "$(sha256sum data/wordformation/ru.tsv | cut -d' ' -f1)"
curl -fL 'https://huggingface.co/datasets/FrancophonIA/UDer-1.1/resolve/0101b3f23108a28cab9986eb3d1006628b604530/ru-DerivBaseRU/UDer-1.1-ru-DerivBaseRU.tsv.gz' -o data/wordformation/uder.tsv.gz
censorly import-wordformation --db data/wordformation/native.sqlite --source uder --lang ru --input data/wordformation/uder.tsv.gz --sha256 960c5f5ca0af8410223722ec9a34007d59c7ab3caf34c2cfbdbc3efadbbb7bed
censorly compile --db data/wordformation/native.sqlite --schema contracts/puzzle.schema.json --input data/article.json --output artifacts/article.puzzle.json
```

The active native CLI accepts only Russian sources. Install the Russian spaCy model as described in docs/morphology.md. Compilation refuses to fall
back silently if native source data is missing. To inspect an exact lemma/POS:
```sh
censorly wordformation-candidates --db data/wordformation/native.sqlite --lang ru --pos ADJ солнечный
censorly wordformation-benchmark --db data/wordformation/native.sqlite --lang ru --data datasets/quality/native-derivation-v3.json --output artifacts/native.json
```

Real-data CI evaluates depth 1 vs 2 and reports per-case provenance, misses
and false positives. Authored examples are diagnostic, not representative.
WordNet and neural models are intentionally absent from that workflow.
Existing puzzle artifacts must be recompiled; do not overwrite live games
without addressing revision/session preservation. Sites API and schema
remain unchanged. No source dataset or private puzzle is committed.

## Reciprocal aspect bridge (v3.1)

An independent CoreRussianVerbs snapshot (CC BY-SA 4.0, 3047 verbs) provides
explicit imperfective/perfective partners. Import only mutually documented
two-member pairs with opposite aspect. This is not a synonym relation.
MorphyNet direct derivatives can use one aspect bridge, including the typed
directional prefix(V,V) + aspect(V,V) + suffix(V,N) path and its inverse.
No other three-hop paths, no arbitrary inter-dictionary graph union.
The rule is needed for alternations such as предполагать/предположить and
объяснять/объяснить. Data limitations remain: both DerivBase and MorphyNet
can contain lexicalized or homonymous false relations even when they agree.
If native UDer has multiple IDs for a lemma/POS, its all-node intersection
also gates supplementary candidates, except for direct edges independently
attested in UDer and MorphyNet. This handles duplicate annotations without
silently accepting every spelling-only supplement. It does NOT solve semantic
homonymy where both sources provide the same relation. Context is not enabled.

```sh
curl -fL https://raw.githubusercontent.com/StorkST/CoreRussianVerbs/f45b2e5ca0a0ae1ef549ad2ebe3ffb91b3c1d168/RussianVerbsClassification.csv -o data/wordformation/aspects.csv
test "$(git hash-object data/wordformation/aspects.csv)" = 54549a5261b4856661ca4f0ddae30c0aebabb5cc
censorly import-wordformation --source core-aspect --lang ru --db data/wordformation/native.sqlite --input data/wordformation/aspects.csv --sha256 "$(sha256sum data/wordformation/aspects.csv | cut -d' ' -f1)"
```

The first full-source diagnostic (without aspect) yielded RU 14/17 correct
positives, 3/17 false positives at depth 1; depth 2 gained no recall and
introduced one additional false positive. EN 7/8 positives, 0/4 false
positives. These are small, authored examples, not population estimates.


## Graph audit and extended diagnostic suite

The shared native path walker is used by both production and
`scripts/audit-wordformation.py`. The current default remains one UDer
edge plus explicit reciprocal-aspect bridges. Experimental shared-base
paths (up, then down; maximum four edges) are measured offline and are
not compiled into production puzzles. The audit evaluates the actual
v3.1 matcher at depths one and two, records its evidence (including aspect
bridges), and tests additive UDer-family alternatives. It retains
original node IDs and relation metadata. A bounded diagnostic exploration
fails closed on excessive branching.

The separate `native-derivation-holdout-v4.json` contains 42 RU and 30 EN
authored cases. These are diagnostics, not a population-wide accuracy
estimate; some lexicalization and homonym labels require human review.
The source-consensus column is a two-source experiment, not meaningful
as a standalone English policy where only one source is loaded. Broader
paths must be evaluated against negative examples before being promoted.
Compilation in native mode instantiates no semantic engine and records
only the native sources for the current language, including the aspect
dictionary when present.

## Russian-only v4 transition

The active frontend selects only the Russian catalog; legacy English puzzles and sessions are not deleted. Native wordformation acceptance now runs only on Russian pinned sources. The v3.1 matcher remains unchanged until full-source component diagnostics and family matching acceptance are available. English and semantic research modules remain historical compatibility code during the transition.

Native CLI defaults to `ru` and rejects English compilation inputs before any batch artifact is written. The `nlp` extra installs only Russian morphology. Legacy semantic workflows are manual-only and use an explicit extra for their historical English experiments.
