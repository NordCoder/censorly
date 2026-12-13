# Stage 06 — linguistic quality

The project-authored cases in datasets/quality/cases-v1.json are deliberately
not derived from the synthetic graph. They express desired game rules and
manually written contexts, not claims about the proprietary original.
They are a small initial diagnostic set, not a statistically representative
corpus. The dev/test split is by example and some lemmas recur; future
evaluation must use lemma-disjoint held-out and external annotated corpora.

Run benchmark with the installed morphology models and a complete local
dictionary. The quality workflow runs separate RU/EN jobs on real data,
both without and with E5. It retains full per-example failures, precision,
recall, F1, false positive rate, per-category breakdown, exact mask
accuracy, WSD coverage and selective precision, unmapped gold and timing.
The E5 threshold grid is calibrated only on dev, with at least three
accepted examples and 90% selective precision required; selected
thresholds are evaluated on test. This is diagnostic only: no automatic
production threshold change. Metrics are null for undefined denominators.
WSD gold is mapped via manually supplied synonymous anchor words; unmapped
cases are reported separately, not silently counted as correct. The
calibrated test metric concerns E5-ranked ambiguous cases only, not the
whole cascade. The timing probe uses an article-shaped concatenation of
test contexts (up to 12k chars), not Wikipedia or a load test.

The alternate Russian importer reads the publicly documented python-ruwordnet
2021 SQLite conversion using the wrapper's table metadata. This is an
additional import path, not a substitute for source licensing review.
Official XML remains supported. The upstream wrapper's code license does
not determine the dataset's redistribution license. The private development
workflow downloads the data; no full database is committed or uploaded.
See https://pypi.org/project/ruwordnet/ and https://www.ruwordnet.ru/ru/.

```sh
python -m pip install -e './apps/compiler[dev,nlp,context]'
python -m pip install ruwordnet==0.0.6
ruwordnet download
censorly import-ruwordnet-db --db data/lexicons/full.sqlite --input /path/to/ruwordnet-2021.db
censorly benchmark --db data/lexicons/full.sqlite --lang ru --data datasets/quality/cases-v1.json --policy config/matching-policies/default.json --output artifacts/quality/ru-lesk.json
```

A green workflow means the evaluation completed, not that quality targets
were reached. Release targets (provisional): precision >= 98% on a broad
negative sample; semantic recall >= 85%; measured WSD selective precision
and coverage; exact surface guesses never fail. Do not tune the benchmark
labels to make results green. Expand the corpus and resolve false positives
before public release.

## First real-data findings

Initial diagnostic runs on 46 matching cases and 15 masks per language:
EN 8/23 true positives, 0/23 false positives; RU 14/24 true positives,
0/22 false positives. Both mask samples were 15/15. Conservative WSD
rejects many acceptable answers. These are small-sample baseline metrics,
not production quality. E5 at the provisional thresholds did not improve
matching recall. Do not equate green CI with linguistic readiness.

Follow-up changes: retain OEWN usage examples in sense descriptions,
explicitly handle suppletive comparative families, verify the Russian
source checksum, and replay alternative E5 thresholds on development
matching outcomes. The replay uses the same typed graph, selects a single
candidate sense only when both thresholds pass, and reports held-out
results without changing runtime defaults. WSD-specific gold remains
sparse and must be expanded; unsafe guessing is not enabled.

## Answer-level contrast experiment (stage 06b)

For ambiguous targets, selecting a single winning synset is sometimes
unnecessary. The experimental ContextualMatcher compares a candidate's
direct typed dictionary evidence across all compatible synsets.
Unanimous direct evidence is admissible without the encoder; otherwise
it requires complete E5 scores and a minimum 0.80 similarity / 0.02
margin between the strongest supporting sense and strongest competing
sense. No unrestricted sense union, no composite paths on abstention,
no changes to explicit WSD decisions, and no new association rules.
The benchmark reports this policy independently of the default matcher,
including dev/test results. It is not enabled for production compilation
until validated on broader, independent negative examples.

Each missed positive is classified as no compatible sense, no permitted
graph path, or context rejection; the JSON report and CI output include
available POS and all supporting synsets. This is a dictionary oracle,
not a valid gameplay policy. RuWordNet importer now checks its documented
N/V/A identifier suffix against POS metadata to avoid silently dropping
unknown-tag synsets. Existing benchmark labels were not changed.

## DerivBase.Ru experiment (06c)

Previous contrast run: RU 17/24, EN 11/23 positive matches; 0/22 and
0/23 false positives, respectively, on the initial diagnostic cases.
RU POS repair improved the strict baseline to 16/24.

DerivBase.Ru is distributed in UDer 1.1 under Apache-2.0
(https://ufal.mff.cuni.cz/cs/node/1924). Download the pinned Hugging Face
mirror and verify the published file SHA-256. The resource was automatically
harmonized and is NOT a synonym dictionary. Parse the 10-column DeriNet
format; preserve only primary derivation edges, and map endpoints only to
unique lemma/POS rows with exactly one known sense each. Duplicate UDer
homonyms, non-derivational edges, secondary links and family membership
cannot create gameplay paths. Imported candidates carry their original
relation label and source. Runtime matching ignores them unless explicitly
enabled, and they cannot participate in composite graph paths.

The workflow evaluates a separate database copy with
--supplemental-derivations and an additional 60 hand-written diagnostic
cases, including hard negatives and previously untested derivational
families. Some common lemmas recur; the set is not a representative corpus.
The new cases are not used to calibrate thresholds. No automatic promotion
to production. Preserve the upstream Apache license and attribution on
redistribution; RuWordNet terms remain a separate release concern.

## Stage 06d: results and optional Wiktionary adapter

The complete UDer import recorded 270473 nodes, 134024 parent edges,
18887 imported candidates and 115137 skipped ambiguous/unlinked edges.
No recall gain on either Russian sample; retain opt-in only.

Answer-level contrast on both samples: RU 17/24 + 5/11, EN 11/23 + 8/13;
zero false positives across 81 negative cases. These small authored
samples are not representative. Contrast remains explicit until compiler
integration and a larger independent evaluation.

Wiktextract format: https://github.com/tatuylonen/wiktextract#word-senses
and https://kaikki.org/. Obtain a dated JSONL or JSONL.gz snapshot with
documented source edition and SHA-256. Wiktionary content is CC-BY-SA /
GFDL; preserve source page attribution, snapshot metadata and license
terms when distributing derived data. No external data is bundled.

```sh
censorly import-wiktionary --db data/lexicons/full.sqlite --input data/lexicons/wiki.jsonl.gz --lang ru --edition ru --version YYYY-MM-DD --sha256 VERIFIED_SHA256
censorly benchmark --db data/lexicons/full.sqlite --lang ru --data datasets/quality/cases-v1.json --supplemental-synonyms --output artifacts/quality/ru-wiki.json
```

The importer streams JSONL, accepts only reciprocal unqualified synonym
links from single-sense entries, both endpoints mapped to unique
monosemous lemma/POS rows in the existing lexical database. Duplicate
entries are disqualified. No antonyms, other link types, new senses or
cross-POS edges are created. Existing contradictory graph relations
still block matching. Supplementary paths cannot be chained. This is
a conservative first adapter, not general sense alignment; full dataset
and quality testing are outstanding. The separate flag does not change
default matching or the DerivBase experiment.

An independent --lemmatized-lesk experiment reuses the loaded spaCy
language pipeline to lemmatize dictionary glosses, labels, members and
bounded related terms. Article contextual lemmas are compared to those
canonical terms. Surface and lemma are not counted as separate hits.
The default Lesk implementation, thresholds and E5 model stay unchanged.
Profile term expansion is cached; E5 passages remain unchanged. The
quality workflow reports this variant separately on both samples for
each language. Do not select thresholds on the held-out results.
