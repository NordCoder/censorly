# RC5 research protocol — registered before results (2026-12-14)

Base: a4492d7e7fd3719488625779759600a7c2ea24fb. Research branch only.
Do not promote to production; no new runtime dependencies or corpus exceptions.

## Hypotheses
| ID | Experiment | Falsifiable prediction |
|---|---|---|
| A1 | DeriNet.RU 0.5 exact edges, siblings, paths and full tree separately | higher coverage than existing source graph; full closure may leak |
| A2 | Replace DerivBase source with DeriNet in equivalent topology | better precision/recall at comparable breadth |
| A3 | DeriNet + MorphyNet | increased candidate recall |
| A4 | Existing graph intersected with DeriNet | reduced false positives at tolerable recall loss |
| A5 | Academic Russian-Derinet | independently annotated families improve ambiguous roots; license gate first |
| B1 | Slovorez exact root signature | catches missing forms; homographs remain |
| B2 | MorphemeBERT | better root segmentation on unseen roots |
| B3 | PaReNT parent retrieval | generates missing edges and alternations |
| B4 | Agreement of B1/B2/B3 | precision gain over single model |
| B5 | Graph + predicted parents | coverage gains without unrestricted root matching |
| C1 | Lemma embedding similarity | filters semantic drift; cannot be used alone for matching |
| C2 | Gloss/definition similarity | separates homonym branches |
| C3 | Morphological evidence AND semantic support | fewer semantic-only matches |
| C4 | Contextual target senses | reduces context-dependent mistakes; measure directional semantics separately |
| C5 | Edge-level semantic validation, then bounded endpoint paths | fewer transitive leaks |
| D1 | DeriNet + root evidence | suppresses formally spurious edges |
| D2 | DeriNet + predicted parent | new paths where dictionaries lack coverage |
| D3 | DeriNet + semantic validation | separates valid and historical relatedness |
| D4 | RC4 + externally supported pairs | improvement against RC4 without regression |
| D5 | CatBoost / logistic baseline over features | better Pareto frontier than rules |
| D6 | Supervised pair cross-encoder | better contextual or lexical decisions than D5 |

## Fixed sources and constraints
DeriNet.RU: UDer 1.1 mirror, revision 0101b3f23108a28cab9986eb3d1006628b604530,
ru-DeriNetRU/UDer-1.1-ru-DeriNetRU.tsv.gz, SHA256
5c769d95a2e49caa7f50f75fdacb1db1f1d2a23aa06a9d3de0364b03ca92ac55.
337632 nodes, 164725 derivational relations according to accompanying README.
CC BY-NC-SA 4.0 for this harmonized release (not the standalone archive's
stated 3.0). Research only. https://ufal.mff.cuni.cz/cs/node/1924
https://aclanthology.org/2022.lrec-1.298/
DeriNet and DerivBase share methodological lineage, not independent votes.
Slovorez 0.1.0 MIT code; model and training-data terms and actual artifact
hash must be verified. https://github.com/heysonanderson/slovorez
PaReNT uses Python 3.9 and pinned old dependencies; separate environment,
not the compiler. https://github.com/iml-r/PaReNT/
MorphemeBERT: verify actual repository/model card and reproducible inference.
Russian-Derinet: https://github.com/mashashaitz/Russian-Derinet ; unclear
redistribution rights; no bulk import pending review.
Semantic validation method: https://aclanthology.org/C14-1163/ ;
adapt as an experiment, not a claim of reproducing paper results.
No copyrighted source data or model weights committed. Record package/model
revisions, hashes, license, runtime and machine. Unknown is not negative.

## Evaluation contract
1. Compare exact/known-paradigm only, RC3, RC4 (when materialized), direct
   source pairs, bounded paths, full closure, intersection and union.
   Separate lexical pair projection from actual full answer enumeration.
2. Frozen old mandatory, stress and RC4 holdout are regression/diagnostic
   sets, not fresh independent test data after RC4 development.
3. New corpus: group by manually reviewed root/sense family (include all
   spellings, reverse directions, ambiguity and bridge triads in same group).
   Separate dev/calibration from sealed test; freeze SHA before model outputs.
   Include inflections, alternation, derivation, prefixes, aspect,
   substantivized forms, proper names, compounds, OOV, homonyms, historic
   drift, lookalikes, semantic-only, ambiguous contextual examples.
   Use multiple reviewers on disputed labels, retain disagreements as
   optional, do not treat all same-root words as positives.
4. Report TP/FP/TN/FN, precision/recall/specificity/F1, coverage, optional
   acceptance, directional asymmetry, per-category errors and witnesses.
   Report family-cluster bootstrap intervals (directions are correlated),
   paired disagreement counts, candidate generation recall, validation
   precision, calibration and abstention. Report runtime, peak memory,
   answer breadth, dictionary/model coverage, article size/decoder parity.
5. Mandatory exact/known forms must survive, no new severe homonym leaks.
   Provisional targets 95% recall and 99% specificity on a reviewed
   independent corpus; not promises. Compare Pareto frontier, no selecting
   on held-out results. Distinguish graph projection from runtime matching.
6. Run single-source baselines, then predeclared combos, ablations, and
   only after reviewing results design new hypotheses. Freeze a new unseen
   test set for every adaptive round. Final promotion requires real article
   compile, Go and Sites parity, licensing and release gate.
