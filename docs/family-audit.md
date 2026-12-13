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


## First full-source run (55038f3)

377485 nodes, 215936 native edges. Independent sources matched 18/22
required positives with 2/16 false positives. Global unique alignment
increased maximum component size from 1230 to 18000; aspect alignment
increased it to 19174, without a single additional required hit.
Guarded alignment reduced the maximum to 2235 but did not improve hits.
These giant components contain unrelated lexical groups; do not promote
global cross-source alignment.

Next diagnostic compares independent overlapping aspect overlays with the
original policies. One confirmed pair can link its native families locally,
but overlays never feed back into DSU or into other overlays. This preserves
nontransitive matching across distinct families. Source-native false
positives remain possible. Native shortest paths and forward/backward
dictionary evidence diagnose the water/driver and penguin misses without
hard-coded matching exceptions.


## Second full-source run (57c34b0)

Aspect overlays: 3928 overlays, max overlay 1381 nodes, 1192359
memberships; no improvement in the 18/22 positives and 2/16 false positives.
Do not enable by default.

UDer water/driver path: water — aquatic — водь — drive — driver.
The dictionary reports four category conversions on this path. By
contrast, the five-edge полагать/предположение path stays in verbs
until its final noun. A universal edge-count threshold would lose wanted
matches. Compare source-local same-category components with local pair
and star overlays; no transitive closure over those overlays. This is a
candidate structural heuristic, not a proven linguistic identity.

MorphyNet explicitly attests пингвиновый; pymorphy3 reports only suffix
predictions, so the former known-only filter drops all inflected forms.
Compare lexical-anchored suffix analogies: only attested lemma/POS,
agreement across predicted paradigms and reverse validation. This is a
controlled relaxation of the known-paradigm-only proposal, not new
derivation evidence. Production and conservative ending display remain
unchanged. Holdouts report historical labels unchanged (including earlier
homonym expectations that differ from the current permissive policy).


## Third full-source run (7e8194c)

All-source Star with anchored paradigms: 22/22 required positives, 0/16
false positives; largest family 510 source nodes. Historical v3 holdout:
17/17 and 7/17 false positives; v4 holdout: 29/30 and 7/18 false positives.
Historical labels include homonyms and lexicalized meanings inconsistent
with the permissive current specification. Keep them unchanged for
comparison. Independent known-only was 18/22 and 2/16. Pair was 18/22
and 0/16. Select Star as the **RC builder policy**, not a production
quality sign-off. Explicit aspect overlays did not improve the required
dataset, so they are excluded for now. Do not mask remaining misses.
