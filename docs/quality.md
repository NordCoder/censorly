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
