# Family audit v4 (experimental)

Run against the complete pinned Russian native database (see wordformation.md):

```sh
python scripts/audit-families.py --db data/wordformation/native.sqlite --data datasets/quality/family-v4.json --output artifacts/native-family-audit.json
```

Six policies: UDer only, MorphyNet only, separate native components, unique
lemma/POS alignments, unique alignments with reciprocal aspect pairs, and a
guard against MorphyNet components anchoring multiple UDer components.
An ambiguous cross-source key is never a union edge. Surface lookup returns
all matching families without merging them. The guarded variant does not
remove ambiguous relations already present in native sources; explicit
aspect connections may still merge UDer components. These are experiments,
not release policies.

The report records node counts, edge counts, quantiles, component histograms,
largest components and largest merger witnesses, all control families, and
bidirectional authored cases. Null expected values are permissive cases, not
failures. Morphology uses all known pymorphy3 analyses for diagnostic query
lookup, not spaCy context or a fully materialized surface index. The animal
family example includes its intended context as metadata; context is not
used for matching. Actual tokenization and materialized forms will need
independent compiler acceptance. Source DB size and process peak RSS are
reported, not the size of a future materialized lexicon.

No production data, source dictionary dump or private puzzle artifact is
published. Reports contain bounded diagnostic samples, not full families.
The old engine remains the default. Green CI only confirms execution and
existing regressions, not the suitability of any proposed policy.
