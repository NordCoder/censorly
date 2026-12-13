# RC6 dynamic matching — architecture and frozen experiment plan

Research branch based on 4143e8b7590d01a386d0505aeb9248c8b45804d3.
RC3–RC5 code, branches, production databases and deployment untouched.

## Architecture
Static comparator: unchanged materialized RC4.7 FamilyMatcher. Compile each
article's complete guess -> occurrence postings (including known inflection)
once; online lookup only. RC4.7 is the strongest validated materialized
static baseline, not a claim that the RC5 pair-projection variants have
been materialized. Record its exact fingerprint. No neural inference online.

Hybrid candidate: prepare only article occurrences, known forms, confirmed
lemmas, Slovorez roots and confidence, dictionary gloss vectors, selected
target sense if context discriminates, and reverse indexes for surface/root.
Global read-only RC4 graph remains an optional source of candidates; do NOT
expand all its accepted surfaces per target during article preparation.
At request time: exact and known inflection first; analyze guess once (use
surface for OOV as explicitly low-trust neural input), look up matching roots
and RC4 graph neighbors intersected with article targets, compute local
semantic comparison for only these candidates. Do not compare every guess
with every occurrence or union surface homonyms into global families.

Sense proxy v1: reuse pinned E5 ONNX, encode Wiktionary definitions (not only
headwords) and local context with target token masked. Preserve separate
records and glosses; select sense only if top/runner-up margin >= .025.
Use explicit per-record related/derived evidence as corroboration, not
unconditional proof. If chosen target sense scores at least .025 worse than
alternative sense on pair evidence, veto derivation (never exact or
inflection). Candidate policy H1: preserve RC4 unless positive contradictory
sense evidence or covered gloss similarity below .78; accept root-only
additions if root confidence >= .70 and selected/best gloss cosine >= .86,
with no explicit contradictory sense evidence. No dictionary gloss means
no root-only reveal. Missing data not an automatic veto of RC4. Report
alternate root-only and root+gloss checks separately if measured.
Thresholds are provisional fixed engineering hypotheses, NOT trained
or chosen after seeing RC6 results. This is not a trained cross-encoder.
A dedicated contextual relation classifier is a subsequent experiment.

Cache guess profiles and decisions with bounded LRU; cache scope includes
article revision, model/source fingerprints and policy. Do not reuse a
decision between different contexts for identical spelling. Exact guess
reveals all spelling-identical occurrences by design. Hidden article data,
glosses and decisions stay server-side; API would return only positions,
idempotent session delta, revision. Future production split:
Worker/D1 handles auth/session/transaction and delegates to private local
inference service if necessary, with timeout/abstention, rate/budget limits,
single-flight, model/version isolation and no cross-user state leakage.
No claim of Sites compatibility; no external inference API or deploy.

## Workload contract
- Frozen original authored mandatory/stress/holdout/wave1/wave2 corpus,
  deduplicated by normalized directed pair, conflicting labels excluded.
- Generated morphology expansion: vary forms of authored positive and
  negative pairs using verified unambiguous dictionary paradigms; retain
  source pair and group, deterministic seed. This amplifies coverage but
  variants are correlated, not thousands of independent linguistic labels.
- Large inflection silver pack from deterministically sampled UDer headwords
  and known OpenCorpora forms, report separately due to shared resources.
- Hard contrast pack: pairs across manually authored unrelated groups
  with normalized orthographic overlap, deterministic and separate silver
  label (cross-group does not guarantee no distant relation).
- Contextual sense pack: authored contexts, positive and negative readings
  of identical target words; exact homonym guesses are positives for both.
  This small set is separate; don't inflate independent count by repetition.
- Synthetic article stress: several size tiers (100/500/1200 unique target
  profiles, repeat occurrences), same deterministic guess schedule both
  jobs; cold unique and warm repeated, report p50/p95/p99, CPU, peak RSS,
  prep time, persisted/serialized index size proxy, lookup candidate counts,
  cache hits, output hashes, no result outside article. This is local CPU
  engine testing, not HTTP end-to-end/concurrent distributed load.
- Generate common corpus once in an upstream job, upload only surface pairs,
  contexts and workload manifest (no source DB/weights). Hash bytes, both
  matrix jobs verify same artifact. Run static and hybrid in parallel on
  same runner class; record environment and distinguish setup/model load,
  article prep and request execution. Do not benchmark baseline by
  re-running full static compile for every guess.
- Pair quality scores by pack; report TP/FP/TN/FN, precision/recall/F1,
  optional counts, context errors and per-case output. Repeated timing
  queries are not independent linguistic tests. Compare metrics only on
  identical case IDs and exact input hash. Frozen old labels are diagnostic;
  synthetic silver labels are not expert gold.
- No release gate; real Wikipedia articles, decoder parity, HTTP/concurrency
  soak, production infrastructure, license review and independent annotation
  required before any release.
