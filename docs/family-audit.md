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


## RC2: ambiguity is a property of a source vertex, not a spelling ban

Actual MorphyNet rows connect лук → лучник and лук → луковый →
луковица. Removing the collapsed noun vertex disconnects those two
descendants in the source. The RC1 category-star policy allowed a
collapsed node to participate in ordinary same-category unions and
cross-category star overlays, even though MorphyNet has no homonym IDs.

RC2 marks MorphyNet vertices for which the same normalized lemma/POS
has multiple disconnected native UDer identities (including singleton
identities). Such a vertex cannot participate in a base union or serve
as a neighborhood center. Each incident edge retains its own branch
overlay, optionally including the ordinary neighbor's existing local
neighborhood; overlays are never inputs to further unions. The ambiguous
surface is still queryable. No word-specific denylist or manual edge is
introduced. UDer identities remain independent and the raw source graph
is unchanged. Missing ambiguity evidence does not prove a node is
unambiguous; neither source contains complete semantic sense distinctions.

The audit compares unguarded star, guarded star and guarded pair policies
on the entire mandatory set and historical holdouts, logging every
mismatch's shared family sources, shortest native paths and ambiguous
vertices on those paths. The actual materialized matcher independently
logs its evidence and fallback-only matches. The old labels and release
gate remain unchanged. Direct upstream edges such as страна → странный,
or historical derivation chains whose modern meanings diverge, cannot be
separated reliably from topology alone. Further pruning must be supported
by independent lexical evidence and measured recall, not by a blacklist
or weakening the mandatory gate. Historical holdouts are diagnostics and
still require a release review.


### Separate coverage defect: unequal derivation depths

The actual UDer witness for учитель / ученик is
учитель ← учить → учёный → ученик, three category conversions.
Increasing every star's radius would also pool unrelated branches.
The experimental directed-fork candidate adds only a pair of same-POS
endpoints reached by distinct directed branches of lengths one and two
from one original UDer identity. It neither expands endpoint families
nor feeds its results back into the graph. The original source edges and
RC2 memberships are unchanged. The candidate is bounded to 250,000 new
pairs; exceeding the bound records a diagnostic and rejects the candidate.
It is evaluated with the unchanged full test suite, not activated in
the builder until real-source precision and resource impact are reviewed.


## RC3: exact endpoint evidence instead of component stars

The real RC2 experiment proved that disconnected-component ambiguity
detection is insufficient: UDer itself connects лук and its descendants
in a single historical component. The MorphyNet path from лучник to
луковица is one same-POS edge followed by two category conversions.
A star takes the Cartesian product of both outer components, creating
relations never justified by the specific conversion endpoints.

RC3 starts with guarded pair neighborhoods, not stars. Additional
two-conversion paths have actual endpoints and an interior segment
of zero or one native same-POS edge. Their direction must be a chain
at the category boundaries; no interior ambiguous pivot is allowed.
No outer component is expanded. Same-POS endpoint pairs additionally
require a matching normalized lemma/POS endpoint pair in two
independent sources by default. This is corroboration, not cross-source
union. The separately tested directed forks add only native endpoint
pairs. All added pairs are nontransitive. The previous star and pair
policies remain auditable; the new audit compares different-POS only,
corroborated, and unrestricted same-POS endpoints, all with forks.

Both candidate generators have explicit pair budgets. The builder
fails closed if a budget is exceeded. This is a new RC policy, not
a proven fix for every historical lexical error. Direct source errors,
homonym labels, and broad same-POS cores remain potential issues.
The mandatory and historical datasets are unchanged.


## Frozen stress corpus v1 (RC3 baseline)

The new corpus is authored before observing RC3 outputs and is kept
separate from the existing 140 directional cases. It contains 305
unordered pairs (610 directional cases) in twelve categories.
Each pair has both directions, a category and a written expectation.
Expected null means genuinely ambiguous or unresolved policy, not a
negative test. The labels describe the intended game relation rather
than etymological truth. Some borderline examples need human review.
Do not edit labels based on the algorithm's output.

Run after building the full RC3 lexicon:

```sh
python scripts/audit-family-stress.py --db data/wordformation/family.sqlite \
  --output artifacts/native-family-stress.json
```

The report uses actual surface-form rows and native node IDs in the
materialized DB, not approximate reverse parsing. It records both
directions, each shared family with its member endpoint IDs and native
within-family path, global shortest native paths by source, lexical
provenance, unmatched endpoints, evidence flags, asymmetric relations,
and candidate breadth percentiles. A shortest path is evidence, not
a semantic proof. The 50,000-node search bound is reported separately
from a disconnected graph. Error flags may overlap and are counts of
unique pairs, not directional test cases. The native CI uploads this
diagnostic JSON even if a later mandatory gate fails. No private full
lexicon or generated puzzle is uploaded.

First record the immutable RC3 corpus hash and metrics. Then review
each anomaly and cluster it by evidence (missing form, native edge,
path not admitted, broad component, ambiguous analysis, etc.).
Compare future policies on this unchanged corpus and separately
author a fresh holdout before promotion. This exploratory corpus is not
yet a release gate; it does not weaken the existing gates. No RC3
matching policy changes in this iteration.

Before inspecting matcher outputs, a second label review moved полк /
полка and the rare чайный / чаечный to the ambiguous category and added
four optional bridge controls. This corrects an intrinsic form ambiguity,
not a measured failure. The first baseline to compare is the final
610-case corpus hash. Homonym triads are derived from optional spokes
and explicit negative leaf pairs. A leak is an error regardless of spoke
coverage; incomplete optional spokes are reported separately.
