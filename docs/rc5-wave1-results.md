# RC5 wave 1 — measured results and next hypotheses

Evidence: commit 14c03f79066fac04316103cc72bc8e7ff2b5d49d, successful run
49169952492 (https://github.com/NordCoder/censorly/actions/runs/49169952492),
job 151258189469, JSON artifact 16699294884. Main CI 49169952479 passed.
Six focused unit tests passed; pinned dictionary downloads and RC3 materialization
succeeded. RC3 fingerprint 59d49ebbcf646dbb95bbb6ddd326cc8233251c04842e7cd477013431852b70d2.
RC4 was not materialized in this workflow; previous same-corpus reference run
49166359168 produced RC4 stress 286/328 TP, 16/186 FP and holdout 154/174 TP,
0/70 FP; its real-article acceptance failed.

## Results (TP/positive; FP/negative; ambiguity excluded)

| Policy | stress 328/186 | RC4 holdout 174/70 | wave1 dev 58/32 | wave1 test 56/40 |
|---|---|---|---|---|
| known only | 72;2 | 32;0 | 12;0 | 10;0 |
| RC3 | 270;20 | 140;0 | 36;4 | 42;4 |
| DeriNet direct | 120;2 | 58;0 | 18;0 | 16;0 |
| DeriNet radius2 | 134;4 | 66;4 | 24;2 | 16;4 |
| DeriNet tree | 162;6 | 84;6 | 26;4 | 20;4 |
| MorphyNet direct | 186;4 | 104;0 | 30;0 | 24;0 |
| DerivBase radius2 | 226;22 | 130;2 | 36;4 | 42;4 |
| DerivBase tree | 264;48 | 158;2 | 46;8 | 48;4 |
| DerivBase + MorphyNet | 256;22 | 146;2 | 36;4 | 44;4 |
| RC3 + DeriNet direct | 272;20 | 144;0 | 36;4 | 42;4 |
| RC3 + DeriNet bounded | 276;20 | 144;4 | 36;6 | 42;6 |
| RC3 supported when covered | 140;6 | 68;0 | 24;0 | 20;2 |

DeriNet source loaded 337632 nodes / 164725 edges / 172907 components /
max component 587; DerivBase 270473 / 134024 / 136449 / 1230;
MorphyNet 104532 / 80485 / 26404 / 213. The larger vocabulary does not
imply better coverage of game pairs. No unsupported claim about DeriNet
source quality beyond this evaluation.

- Reject DeriNet as RC3 replacement or hard filter: mandatory positive
  cases fail (DeriNet tree 0/24, coverage-based RC3 restriction 4/24).
  The source-projection endpoint policy differs from RC3's expanded
  materialized forms; isolate coverage and topology before explaining this gap.
- Direct DeriNet addition is a candidate: +2 stress TP, +4 historical
  holdout TP, zero added FP; no gain on wave1. Bounded additions introduce
  four FP on historical holdout and four FP on wave1 overall. Test the
  marginal value against actual RC4 rather than adding these counts.
- DerivBase full tree improves wave1 test from 42/56 to 48/56 TP at
  the same 4/40 FP, and historical holdout from 140/174 to 158/174 TP
  with 2 FP. Stress precision is much worse (48 FP), mandatory also fails.
  Use as a candidate generator, never as unconditional closure.
- Known-paradigm alone produces 2/186 FP in stress. Preserve inflection
  semantics; investigate ambiguous surface labels separately, not by
  silently changing the frozen test labels.
- Wave1 overlaps older corpora on 26 normalized surfaces. Its dev/test
  groups have disjoint surfaces, but root-family independence is not
  verified and labels have one author. Only 20 unique negative pairs
  in wave1 test, so 0 FP is not proof of high population specificity.
  The source experiment is a pair projection, not full answer indexing.
- The artifact contains individual case predictions; summary log contains
  aggregate confusion counts. This report does not claim per-case artifact
  inspection, nor new model inference.

## Wave 2 (proposed, not implemented)

W2.0: instrument coverage by exact lemma, known paradigm, anchored
suffix, source endpoint and native topology; report every failure and
witness on dev, retain optional cases separately. Reproduce RC4 control
in the same workflow or identify its exact snapshot fingerprint.
Measure candidate-generator recall (oracle upper bound) separately
from validation precision and full answer breadth.

W2.1: use RC4 + direct DeriNet + DerivBase tree as candidate pool.
Protect exact/known forms. No union of native IDs. For candidate additions
only, compare source-local path length, direction, direct MorphyNet
agreement and path edge support; do not filter RC4 simply for missing
DeriNet agreement.

W2.2: integrate verified Slovorez or MorphemeBERT (actual model artifacts,
license, pinned hashes, isolated CPU inference). Evaluate coverage and
root agreement independently, then intersect with graph-generated
candidates. Test alternation and compounds separately, never trust
root equality alone.

W2.3: reproduce semantic-validation idea with existing E5 context
infrastructure or verified Russian lexical embeddings. Compare lemma
similarity vs gloss/sense evidence, calibrate only on dev, no universal
threshold chosen from holdout. Test hard synonyms, historical drift,
homonymous branches and genuine semantically distant derivatives.

W2.4: compare simple logistic/CatBoost feature baseline and explicit
ablation of path, morphology and semantics. Add a new root-grouped,
human-reviewed test set frozen before inference; previous test results
are now diagnostic, not independent evidence for a new tuned model.
Prefer constrained additions plus separately validated vetoes; preserve
mandatory controls and report precision/recall intervals by family.
No promotion until actual materialized matcher and real article decoder
parity pass. No RC5 production changes.
