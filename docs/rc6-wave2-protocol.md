# RC6.2 — relation classifier and source-local candidate recovery

Research only, original RC6.1 unchanged. Baseline 1445262110a754073dbdda79bf9fcc02a2fa18e9, run 49176204969. Reuse the exact frozen workload hash f3b550f404ee92a455670951976ec547679b568300f7ab96ea226bdc6a818a35 and previous reports. No production changes.

## Measured failure attribution
805 errors, from all three downloaded artifacts joined by case ID:
- 403 no_candidate FN (58 authored, 344 expanded, 1 context);
- 16 missing-gloss FN;
- 191 new root_gloss FP (28 authored, 150 expanded, 12 contrast, 1 context);
- 181 inherited graph_gloss FP (36 authored, 132 expanded, 13 context);
- 14 inherited inflection FP (including сыр / сырой, a label/ambiguity issue).
Recovered 393 positives, removed 6 FP, introduced 191 FP, no lost positives.
All 12 contrast FP involve бисероплетение and плетение/переплетение/плетёнка variants: compound-component semantics may be disputed under actual game rules; keep labels unchanged and report separately. Selected contextual profiles 9/24; evidence is too weak to guarantee WSD.
The old corpus is observed and partly generated. It is not a fresh test.

## Hypotheses
H1. Add native direct, bounded and full source-local DerivBase, DeriNet,
MorphyNet tree evidence to the candidate pool. No union of native identity
graphs, no unconditional full-tree acceptance. Also consider all shared
Slovorez roots with confidence >= .40; no arbitrary fuzzy root equivalence.
H2. Fit a small CatBoost classifier on numeric features: source coverage,
direct/path/sibling/tree, graph membership, root confidence/length,
root coverage, normalized spelling similarity, record links, maximum/mean/
minimum and reciprocal-best gloss cosine, top/second sense gaps, gloss
lemma mentions, sense counts, missingness, context-conditioned scores.
Do not pass raw word strings, IDs, embeddings, labels, pack name or
source seed as features. Preserve exact and known inflection.
H3. Compare constrained additions (retain RC4) and full learned relation
validation (can veto RC4); both use candidate restriction. Compare fixed
thresholds .50/.75/.90 and a calibration threshold selected by a
false-positive budget. Include graph-only and root-only ablation
and a graph+lexical no-semantic model; report each on identical rows.
H4. Avoid leakage across repeated forms, reversed directions, and shared
endpoints: group by connected components of normalized surfaces and all
known lemmas; unknown surface stays in its own identity, no context labels
used in splitting. Include shared authored group IDs where meaningful
(authored/paradigm seeds); do not connect unrelated silver contrast groups.
Assign components to 5 balanced deterministic folds. Three folds train,
one calibrates, one evaluates per rotation. Verify endpoint identity
disjointness; report giant component and class coverage, fail if split
cannot be made. This is retrospective grouped cross-validation, not proof
of generalization to entirely novel roots. Report context subset separately.
Context examples may be held together by same target. Train only on
authored and paradigm expansion labels; weight duplicates by source
group/pack so generated variants cannot dominate. No optional or
silver labels in training. Each fold calibrates on authored/expanded only.
Fixed hyperparameters, no threshold selection on evaluated fold.
H5. Add a new authored challenge pack of word families disjoint by normalized
surface from previous corpus. Do not train or calibrate on it. Evaluate
ensemble of fold models with median calibrated threshold, not choose after
seeing new labels. Independently authored labels still need human review.
H6. Report per-pack TP/FP/TN/FN, recovered/lost positives and newly/removed
FP, oracle candidate recall, coverage, calibration thresholds, group sizes,
individual cases and feature importance. Verify exact RC6.1 and RC4
reproduction against previous prediction artifacts before comparing.
Measure feature extraction and fitting time only; this iteration is an
offline pair classifier experiment, not yet integrated in lazy article
index or timed HTTP service. Only a winning policy gets runtime
implementation, parity checks and cache/memory optimization next.
No release gate.
