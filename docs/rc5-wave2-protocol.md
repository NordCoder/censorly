# RC5 wave 2 — predeclared neural validation protocol

Parent: wave 1 results commit 9cd6e7e6e2877500fe1f3a5b807eaa3eb9774d27.
Research only. No deployment, no production dependency changes.

## Ready models
- Slovorez 0.2.0, bundled slovorez-flash model, Linux CPython 3.12 wheel
  SHA256 a134bf1ee0bbfcaa121afdc889de90d3f127efb3da0f44a05e7801521a162857.
  PyPI attested upstream commit 6710f4dc9fbc36df88fadd27cbc541c4200fdadc.
  https://pypi.org/project/slovorez/0.2.0/
  https://github.com/heysonanderson/slovorez
  The model is trained on lemmas; do not silently apply surface-only
  segmentation as a morphological oracle. Code MIT; bundled dictionary and
  training-data terms require separate review. Record distribution and files.
- Existing E5Encoder, intfloat/multilingual-e5-small ONNX pinned at
  fd1525a9fd15316a2d503bf26ab031a61d056e98 (existing context workflow).
  Record exact downloaded model/tokenizer SHA and encoder fingerprint.
  Encode lemmas as passage on both sides for symmetric cosine. This is a
  lexical proxy, not contextual WSD or a reproduction of semantic-validation
  paper scores. No LLM or network inference.
- MorphemeBERT and PaReNT deferred to separately reproducible adapters:
  NKRJ model downloads/weights and licenses need verification;
  PaReNT has a separate legacy dependency environment. No claim of testing
  either in this wave.

## Experiments
1. RC3 and actual RC4, unchanged; known-paradigm only.
2. Candidate oracle: baseline + DerivBase full tree + DeriNet direct +
   MorphyNet direct. Record missing positives and candidate-pool false positives.
3. Root equality (control only); exact matching roots from known lemma
   analyses, root confidence threshold, no substring/fuzzy matching.
4. Graph-supported root equality; graph-supported E5 similarity; both;
   either; high-confidence graph-direct exception.
5. Constrained addition to RC3/RC4 vs validation of the whole graph pool.
   Always protect exact/known paradigm; distinguish additions from vetoes.
6. Root + E5 outside existing dictionary paths (explicitly diagnostic;
   candidate recall may increase but homonyms/synonyms can leak).
7. Select semantic threshold from fixed [0.65,0.70,0.75,0.80,0.85,0.90]
   and root confidence from [0.0,0.7,0.85] using wave1 dev ONLY.
   Selection requires no new dev FP relative to baseline count, then
   maximizes dev TP, ties favor fewer FP then stricter thresholds.
   If no candidate meets criterion, abstain and report unavailable.
   Include fixed controls independent of calibration.
8. Fresh wave2 corpus is frozen before inference; all previously observed
   corpora are diagnostic, wave1 dev is calibration. New test groups do not
   intentionally share roots with wave1; check exact surface overlap and
   report it. Human reviewer not available; labels provisional.
9. Per-case predictions, known lemma counts, missing roots, root confidence,
   cosine, coverage, candidate oracle, category confusion, paired changes,
   family-bootstrap intervals for fresh corpus. No source raw IDs or model
   outputs containing training data uploaded; authored test words and
   aggregate features only. Report package/model fingerprints and timings.
10. No production promotion even if thresholds pass. Actual materialization,
    candidate breadth, fresh human review and real articles still required.
