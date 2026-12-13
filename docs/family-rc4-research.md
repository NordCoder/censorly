# Family RC4 research — evidence before graph closure

Date: 2026-12-13. Research only; no matching policy or corpus changes.

## Reproducible baseline

- Source commit: 82ab22b889c6af8b1b5c9ad2661cb5c8f23bfade
- Native run: https://github.com/NordCoder/censorly/actions/runs/49149936189
- Policy: family-guarded-endpoints-v4.0-rc3
- Lexicon fingerprint: 59d49ebbcf646dbb95bbb6ddd326cc8233251c04842e7cd477013431852b70d2
- Stress corpus SHA-256: e44e27bb894ec6c7c2903fe41627b09fcc1a481d727f006d50f5822aa769ca82
- 270/328 positive directions accepted; 20/186 negative directions accepted; 96 optional; 39 anomalous unordered pairs; zero asymmetric pairs.
- 18 of 29 missing positive pairs have a native path from actual materialized endpoint IDs; 11 have no path found, including 3 with missing endpoints. This is not a proof of absence from every possible source or analysis.
- Candidate breadth p50 384, p95 5326, p99 8966 accepted surfaces; max observed 11090. Surface counts include inflections and do not equal lexical family size.

## Complete anomaly inventory

| Class | Count | Pairs | Candidate investigation |
|---|---:|---|---|
| Existing prefix/complex paths | 6 | закон/беззаконие; сила/бессилие; помощь/беспомощность; считать/подсчёт; строительство/перестройка; игра/переигрывание | typed paths; directional and prefix evidence; no blanket long-path acceptance |
| Existing derivative paths | 11 | певица/пение; танцор/танцевальный; водитель/вождение; изобретатель/изобретение; производитель/производство; организатор/организация; учительство/учительница; покупатель/покупка; продавец/продажа; воспитатель/воспитание; исполнитель/исполнение | exact siblings; bounded branch extension; verified aspect pairs |
| Existing adjective/animal path | 1 | пингвинёнок/пингвиновыми | exact source-local noun/adj sibling pair, review guards |
| Missing path or form | 11 | нести/ношение; имя/безымянный; смысл/бессмысленность; писатель/письменный; начинать/начал; поднимать/подъём; олень/оленьих; заяц/зайцевые; космос/космический; энергия/энергетический; электростанция/электростанционный | separate morphology, source coverage, aspect and allomorph audits; no guessed root equality |
| Homonym descendant leak | 2 | луковый/лучница; косарь/косичка | sense-partitioned lexical evidence; reject broad component cross-products |
| Other accepted negatives | 8 | мышь/мышца; банка/баня; сыр/сырой; рожь/рожать; песок/пёс; песчаный/псина; бобр/боб; суд/судак | upstream edge quality, historic relations, form ambiguity, separate label review |

Historical holdout misses читатель/чтение and работа/безработица are additional research targets. Seven missing stress sibling pairs have a two-edge native witness through one verb: водитель/вождение, изобретатель/изобретение, производитель/производство, организатор/организация, покупатель/покупка, воспитатель/воспитание, исполнитель/исполнение. Five have paths in both current derivation sources (not necessarily identical paths). This is an opportunity count, not a measured improvement.

### Label issue found independently of graph tuning

The frozen stress label for сыр/сырой is false, but сыр is also the masculine short form of сырой. See https://gramota.ru/meta/syroy and https://ru.wiktionary.org/wiki/сыр. Under the existing surface-ambiguity policy it should be ambiguous or an inflection control, rather than a hard negative. The frozen v1 corpus is NOT edited here. Record a separate reviewed corpus revision with rationale; retain the exact v1 report for comparison. Review old context-dependent negatives such as лучник/лук, брачный/брак and замочный/замок under the same policy. Do not use relabeling to hide genuinely unrelated descendant matches.

## Verified additional evidence

### Existing pinned sources

Direct inspection of MorphyNet at 378144f64df58c78db5245af19d16a511ccecf3a confirms пингвин -> пингвинёнок and пингвин -> пингвиновый, носить -> ношение. The source has no incident row for олений, зайцевый, космос, космический or электростанционный. This confirms MorphyNet coverage gaps, not the state of all resources.

CoreRussianVerbs at f45b2e5ca0a0ae1ef549ad2ebe3ffb91b3c1d168 contains reciprocal начинать/начать, поднимать/поднять, продавать/продать entries. Do not treat every pair as a derivation or automatically union the verb families: the table also includes suppletive and semantic aspect partners. For нести/ношение, the observed носить/ношение edge alone does not establish a safe link from нести.

### Russian Wiktionary and Wiktextract

Primary candidate for a new branch-aware evidence layer. Sample pages show distinct headword sections for лук and коса, with different related word lists: https://ru.wiktionary.org/wiki/лук and https://ru.wiktionary.org/wiki/коса. These are positive evidence of separate lexical branches. The mere absence of a word in a list is NOT negative evidence. Related sections may contain noisy entries and broad root lists.

Verified missing-pair evidence: космос lists космический (https://ru.wiktionary.org/wiki/космос); энергия lists энергетический (https://ru.wiktionary.org/wiki/энергия); олений explicitly refers to олень (https://ru.wiktionary.org/wiki/олений). These are source page observations, not proof that the current JSONL extractor retains all fields or that the new matcher works. Also бессилие records formation from сила (https://ru.wiktionary.org/wiki/бессилие). The чтение entry links читать but broad root lists may also contain semantically distant words (https://ru.wiktionary.org/wiki/чтение).

Kaikki Russian-edition raw data: https://kaikki.org/ruwiktionary/rawdata.html. The postprocessed Russian dictionary page currently reports ~1.7 GB JSONL and ~475k distinct word forms; use a pinned raw dump and actual hash instead of mutable latest URLs (https://kaikki.org/ruwiktionary/Русский/index.html). Stream JSONL into a separate SQLite research DB, filter lang_code=ru, retain raw entries and per-entry identities, original spelling/stress, POS, related tags and form links. Inspect extraction before assuming separate homonym records. The Wiktextract Russian extractor handles related blocks, including broad root lists, and has related/derived/form_of/etymology fields. Its derived field can also contain phraseological entries: do NOT import it indiscriminately. Verify exact pinned extractor code/schema and sample output. Do not collapse entries into normalized lemma+POS.

MorphyNet is Wiktionary-derived (https://aclanthology.org/2021.sigmorphon-1.5/), so MorphyNet plus Wiktionary are correlated evidence, not two automatically independent votes. Track original lineage and whether an edge comes from a distinct lexical analysis, a copied dictionary, or an algorithm. Preserve attribution and review CC-BY-SA obligations before redistributing generated data (https://en.wiktionary.org/wiki/Wiktionary:Copyrights).

### Other sources and tools

- DeriNet.RU 0.5: >300k lexemes and >164k derivational links, CC-BY-NC-SA 3.0 according to https://ufal.mff.cuni.cz/derinet and https://aclanthology.org/2022.lrec-1.298/. Uses an approach based on the DerivBase.RU rule model; do not assume independent evidence. Research-only evaluation until licensing and lineage are cleared.
- Tikhonov synchronic derivational dictionary: https://search.rsl.ru/ru/record/01001237312. Ideal kind of evidence, but no verified downloadable machine-readable derivative-family dataset with adequate reuse rights was located. Do not scrape or redistribute copyrighted dictionaries without clearance.
- Kuznetsova root data: https://github.com/tabidots/ru_roots. Retains homographic root IDs and allomorphs, but the README explicitly warns about diachronic groupings. Data rights not established; no automatic ingestion.
- RNC segmentation: https://ruscorpora.ru/page/instruction-derivation/ and https://morphemes.mca.nsu.ru/. Useful for segmentation features; not a family oracle. Research https://jle.hse.ru/en/article/view/22237 explicitly identifies semantic limitations of automated morpheme segmentation. Segmenter models (including CNN/ONNX) are optional offline candidate features, not a synonym matcher, not required for initial stages. Model/data licenses and evaluation need separate review.

## Proposed architecture: explicit pair relation with provenance

Keep existing normalization, morphology, private artifact formats and runtime. Replace automatic broad component closure gradually with a materialized lexical relation. Distinguish:

1. Exact/attested inflection: preserve every accepted lexical analysis; no family chaining through a shared surface.
2. Direct derivation: native edge with source-specific IDs and rule. Inspect upstream edge confidence; disputed or merely historic connections must not automatically become unions.
3. Typed bounded paths: directed ancestor/descendant, exact siblings, unequal-depth forks, constrained middle verb/aspect/prefix links. Enumerate endpoint pairs only. No path may use an output pair as a new edge.
4. Branch evidence: explicit separate homonym records or numbered modern root-family IDs; positive assignment to disjoint branches can reject a proposed cross-branch pair. Unknown assignment is not contradiction. Never infer that all homonyms are interchangeable.
5. Missing relation: direct attested lexical link or validated productive derivation candidate with independent evidence; no unrestricted suffix stripping, global stem equality or automatically accepted string similarity.

For every pair retain native path, rule category, branch IDs, evidence source and lineage, positive/conflicting evidence, final decision and reason. A sparse pair table (or size-two family representation) suffices for nontransitive accepted pairs. Preserve exact surface-to-lexeme lookup and expand accepted endpoints into forms only after pair decision. Compute unique-lexeme breadth, surface breadth, per-source contribution, path/edge provenance, and per-article budgets. Do not cap correct answers arbitrarily. No runtime NLP, embeddings, contextual WSD, synonym matches or hand-authored denylist.

## Implementation and experiments

A. Freeze baseline, save full report and make reviewed separate corpus version. Add a held-out family-group split, not merely random directional rows. Labels describe game policy. Do not report the same tuned 610 tests as independent generalization.
B. Shadow experiments on existing full data: exact direct siblings, directed chains, bounded asymmetric-depth branches and aspect overlays. Test each independently and in combinations. Compare additions AND deletions and inspect negative controls such as косарь/косичка. Keep RC3 active.
C. Import a pinned sample then full Wiktionary dataset to a separate evidence store; validate source schema, identity, sense partition, links and licensing. Measure coverage and contradictions on all 39 pairs plus fresh non-overlapping families before merging.
D. Separate edge vetting from path composition. Test pruning or penalizing uncorroborated historical/ambiguous links, exact endpoint pair acceptance, and reduced same-POS closure. Compare raw breadth and actual lexical breadth. Never approve a rule solely because it fixes the known tests.
E. Materialize candidate RC4 and evaluate actual FamilyMatcher, not only approximate graph metrics. Require mandatory legacy/boundary tests unchanged, no regressions in inflections or пингвин/пингвиновые, full precision/recall, triads, fresh holdout, deterministic fingerprints, article acceptance and Go/Sites parity. Publish only after real measurements. Goals, not results: ≥90% stress recall and ≥95% specificity on a reviewed corpus, with no known severe homonym leaks and improved breadth; tune only development set. Target thresholds must be reviewed against genuine independent test results.

No new source imported, no algorithm promoted, no CI execution claimed for this research document. Remaining blocker: full real-article acceptance.


## RC4.1 implemented shadow experiment

`scripts/audit-family-siblings.py` compares the actual RC3 matcher with
seven additive candidate policies: all exact siblings, verb siblings,
UDer verb siblings, guarded siblings, guarded verb-or-mixed-POS siblings,
corroborated siblings and a guarded hybrid (UDer verb OR corroborated).
The graph uses real materialized native node identities, not guessed
lemmas or previously accepted pairs. Cross-source corroboration requires
the same spelling/POS parent and both endpoint keys in a single native
parent identity in the other source. This does not imply statistical
independence. A MorphyNet parent with multiple matching UDer identities
is treated as collapsed even if those IDs share a historical component.

Every experiment uses the full materialized graph and actual persisted
surface forms, but projects only the targets in the five frozen datasets.
It does not rebuild a candidate DB or activate an RC4 policy. It reports
all newly accepted directions and their exact parent/child IDs and edge
kinds, recovered positives, new false positives, optional changes, all
category metrics, stress asymmetry, homonym triads and breadth increments.
The candidate witness budget fails explicitly rather than truncating.
Baseline corpus hashes and snapshot fingerprint are included in the
report. The CI artifact is `native-family-siblings.json`.

A purely additive policy cannot remove RC3's existing false positives.
Choose candidates after reviewing the full result, then combine with
separate edge vetting and fresh holdout before promoting a new policy.
No corpus labels or production matcher were changed.


## RC4.2 implemented shadow experiment

`scripts/audit-family-paths.py` projects six policies on the same immutable
RC3 snapshot and five frozen corpora. Prefix chains and forks require two
actual category-changing edges and an intervening native prefix edge.
Verb bridges allow a single native verb-to-verb edge between two derived
endpoints, with separate results because such edges may be historically
or semantically noisy. The reciprocal aspect source is read from the
existing native DB (not the RC3 family DB); both endpoints must align
uniquely to verb identities in the same derivation source, with the
collapsed-parent guard. Direct aspect and one-derivative-on-either-side
aspect paths are measured separately. No path contains more than one
aspect step, no repeated node, and no inferred relation is reused as
an edge. Paths are generated symmetrically and intermediate collapsed
MorphyNet identities are excluded. The all-typed union is a separate
experiment, not a production change.

The report includes the aspect source identity and hash, alignment
coverage, exact accepted witnesses, all category metrics and breadth
deltas. A per-surface visit budget fails explicitly rather than
truncating. This is additive shadow evaluation, not proof of
lexical correctness: prefix or verb links can be historical, aspect
partners may be suppletive, and a unique spelling/POS in a source
does not establish an unambiguous sense. Evaluate results before
combining RC4.1 and RC4.2 or activating anything. No runtime or corpus
changes; no claim of measured recall improvement until CI completes.


## RC4.3 implementation: isolated Wiktionary evidence store

A research workflow streams the current Russian-edition raw Wiktextract
gzip export from Kaikki. The source page on 2026-12-13 reported the
2026-12-02 dump extracted 2026-12-11, 299.5 MB gzip / 2.5 GB JSONL.
The moving URL is NOT a pinned dependency. Research CI records the
observed compressed-file SHA-256 and metadata page hashes before/after,
and labels the snapshot observed_not_approved. Identical date lists
are only a consistency check, not proof of upstream immutability.
To reproduce the exact snapshot later, retain the original compressed
file privately with its manifest; the workflow deliberately does not
upload the dump or database. A reviewed pinned snapshot and attribution
are prerequisites for any production use.

`wiktionary_evidence.py` imports only lang_code=ru, streams bounded
JSONL records, retains line number and line digest as record identity
within the snapshot, and stores original spelling/POS, form links,
related/derived link types and tags, and selected lexical fields.
Do not equate one record with a proven sense or merge by normalized
spelling. Accent/ё folding is lookup-only. The build checks source hash
before and after, validates SQLite integrity and publishes exclusively.
Full scope has basic coverage sanity checks; fixtures cannot masquerade
as full imports.

The audit checks all five frozen datasets, reports direct source links,
shared records and explicit branch assignment observations. Links are
not accepted automatically: derived may include phraseology; related
may include broad historical root lists; a missing link is not a
contradiction. The branch probe is evidence only and not a veto.
Reports exclude copied glosses, full source and database. MorphyNet and
Wiktionary share lineage. No new runtime or compiler dependencies,
no RC3 policy or corpus changes, and no legal clearance is implied.


## RC4.4 branch-conflict shadow audit

RC4.1 full CI 49154040402 succeeded. On frozen stress: corroborated
siblings recovered 8 positive directions (278/328) and added zero false
positives (20/186 remain). Verb siblings recovered 14 and added two false
positives; all siblings recovered 16 and added six. All mandatory cases
remain unchanged. This is projection evidence, not a promoted policy.

RC4.3 run 49155094250 downloaded 314045547 bytes and recorded SHA-256
234f0190a951250c1dcec0d1cebf989d8bfc7422cd0c8bcaf6c500def084691b,
but failed in the entry discriminator. Wiktextract upstream
(src/wiktextract/wiktionary.py, page_handler) explicitly emits
{title,redirect,pos:"hard-redirect"} with no lang_code. The importer
now counts and excludes this known record type, rejects malformed
redirects and unknown schemas with line/key diagnostics. Full import
still requires a successful retry; the exact failed source row was
not retained in the original log. The retry verifies the observed hash
rather than silently switching dumps. Licensing remains research-only.

BranchEvidence considers exact headword spelling (preserving ё) and
POS, excludes form-of records, and requires positive explicit related
links from separate records to both native endpoints. Disjoint record
assignments are evidence of possible branch separation, not a complete
semantic partition. Missing assignments never imply a veto.

BranchAudit tests whether one such pivot cuts all native paths inside
an actual materialized shared family. It requires a real internal path
before the cut; disconnected endpoint overlays, search budget exhaustion,
or a different surviving path are unresolved and preserve the relation.
All native endpoint combinations in every shared family must be cut.
Exact/known inflection is independently protected. Two shadow policies
compare cut-only and cut with explicit endpoint related-link rescue.
Evaluation is over all frozen datasets, regardless of labels; reports
include removed false positives, lost positives, optional changes,
triads and exact native/dictionary proof. No source or matching policy
is promoted. This narrow experiment will not detect every bad edge or
homonym bridge: direct bad edges and missing branch assignments need
separate evidence. It does not claim that distinct extracted records
are definitively distinct semantic senses.

The separate Wiktionary research workflow now also builds the unchanged
RC3 native lexicon and runs the branch audit after successful import;
only JSON reports are uploaded. Neither database is distributed.


## RC4.5 full-graph edge quarantine research

Verified run 49155768572: the exact pinned research hash imported
490477 Russian records, 4414961 forms, 4666071 related links, 67079
derived links, 1003555 hard redirects (excluded), SQLite 2406477824
bytes. Stress coverage 291/305 pairs have both endpoints, 162 have a
related link and 32 share an entry. Neither derived nor related is
automatically trusted as a modern derivational relation. RC4.4 removed
four false-positive directions (косарь/косичка and луковый/лучница),
no lost positives. RC4.2 typed union recovered eight directions without
new false positives, and added eight optional directions. The RC4.1
corroborated policy recovered eight. These are separate measurements;
do not add the gains until combined evaluation.

RC4.5 computes exact native endpoint support over the whole graph,
before any corpus evaluation. Signals: another native source has the
same unordered spelling/POS pair (correlated evidence, not independence);
a Wiktionary headword has a related link to the other endpoint; both
directions are listed. No support is unknown rather than a negative.
A missing Wiki relation is deliberately NOT a semantic verdict.

Experiments:
- control: reconstruct unchanged RC3 family topology on the actual
  materialized nodes; require identical family surface sets for every
  evaluated target before interpreting any policy.
- direct_only: no component expansion, all original native edges as
  exact nontransitive pairs plus same-node forms.
- quarantine: build RC3 topology from supported native edges only;
  unsupported original edges survive solely as direct pairs and never
  seed further paths.
- supported_closure: require at least one corroborating source signal
  for every edge admitted into the topology.
- strong_closure: require exact cross-native pair or reciprocal Wiki
  links.

The last two policies deliberately expose the recall cost of missing
evidence. The filtered graph recomputes the original RC3 ambiguity guard,
so each projection is intersected with the original RC3 family relation
and restores known inflection/exact independently. No policy can add
answers in this experiment. Reports include edge support by source/rule,
topology, lost positives, removed false positives, all category metrics,
breadth, triads, asymmetric directions and actual baseline path examples
annotated with support. The shortest witness is not a proof of absence
of all alternate paths. This is diagnostic, not a released algorithm,
and does not edit corpus labels or hard-code word pairs. Unknown edge
quarantine and positive-only pruning are measured separately rather than
assuming either is universally correct. Any production use still requires
approved source retention/licensing, combined evaluation and independent
holdout. Full CI is needed to validate the results and resource costs.


## RC4.6 combined materialized research snapshot

The first candidate is intentionally conservative about policy selection:
unchanged RC3 closure, corroborated siblings, typed prefix and verb
bridges, and reciprocal aspect derivatives (not standalone aspect pairs,
which changed optional suppletive cases). RC4.5 closure pruning is not
selected before its complete results. New Wiktionary-only edges and
previously missing native vertices are not introduced yet. The candidate
does not claim to resolve every anomaly.

The builder copies the immutable RC3 DB to a new file, retaining the
factored base families, native nodes and forms. It enumerates the full
graph for additions (no corpus input), storing exact endpoint pairs with
rule and native witness in rc4_added. It enumerates potential branch
cuts from positively assigned separate records and verifies actual
in-family paths before inserting rc4_veto. Alternative base families
remain independent evidence. Direct related-link rescue is preserved.
An addition cannot recreate a pre-existing base family pair; paths with
explicit internal branch conflict are rejected absent direct support.
No new edge becomes a traversal input. Budgets fail explicitly.

RC4 has its own SQLite application ID and research-only policy metadata;
the normal RC3 reader rejects it. The materialized reader uses a single
nonrecursive SQL query over original surface endpoints, the factored
family relation minus per-family vetoes, and exact added pairs. It works
with the real FamilyMatcher; shared-family ID intersection is not a
valid acceptance surrogate for a veto-capable relation. Build metadata
includes RC3 fingerprint, exact evidence snapshot and aspect source,
selected rules, deterministic row-based fingerprint and pair counts.
Exclusive publication and integrity/FK validation protect the previous
snapshot. The combined report measures actual lookup and fallback, all
five frozen corpora, all directional changes, mandatory gate, triads,
asymmetry and candidate breadth. CI uploads JSON only.

This is research materialization, not production promotion. Per-family
cut with direct rescue is a node-level implementation of the earlier
surface audit; exact joint behavior must be measured, including any
differences when multiple surface analyses exist. Legal/source retention,
RC4.5 selection, independent holdout, full real article compilation and
runtime acceptance remain pending. The diagnostic workflow does not
turn a failed candidate metric into a successful production release.


## RC4.7 independent holdout and materialization stabilization

RC4.5 completed successfully but all global pruning policies failed
mandatory coverage: direct 14/26, quarantine and supported 16/26,
strong 10/26. Stress scores respectively 214/328 & 14/186 FP,
264 & 18, 262 & 8, 236 & 4. Retain the RC3 base. RC4.6 run
49159545110 failed at the 5,000,000 branch-candidate budget. The
root cause was enumeration of all positively assigned endpoint pairs
before testing whether the pivot was an articulation point at all.

The candidate generator now first discovers connected components
incident to the pivot after its removal. Pre-existing disconnected
components are excluded, cyclic/non-articulation pivots skipped.
Only explicitly assigned disjoint record signatures in different
components are joined; duplicate pairs per family are deduplicated.
The same endpoint_cut and direct-rescue verification remains final.
The budget remains 5 million distinct candidate pairs, not raised.
Regression tests compare to exhaustive certificates and cover cycles,
missing assignments and unrelated disconnected components. Full-scale
performance must be measured, not inferred from the smaller tests.

A separate frozen holdout has 136 unordered pairs / 272 directions,
authored before seeing any combined materialized result. No normalized
surface overlaps the five development sets; no claim of complete
root-family disjointness or expert-reviewed labels. Ambiguous examples
are excluded from scored metrics. The combined actual matcher now
reports holdout results against RC3 with tentative 90% recall and 95%
specificity thresholds, separately from mandatory checks. Preserve
this holdout; any later tuning requires a fresh holdout. Release gate
is explicitly false regardless of lexical scores until full real
article acceptance and source approval. No production changes.


### Real article research gate

The research workflow now captures actual current Wikipedia revisions of
three fixed titles (Пингвиновые, Солнце, Город), records their revision
IDs and exact snapshot hashes, and uses the existing real-article
acceptance routine against both RC3 and RC4 on the identical content.
No guessed revision IDs. Each sample has a mandatory title probe. The
existing checks require at least 1000 words, sections, deterministic
compilation, publication limits and exact Sites decoder posting parity.
The CI job fails if candidate article acceptance fails, including
network/model/source setup failures. Snapshot text and compiled private
answers stay local to the job. The report preserves IDs and checksums;
exact reproduction requires retaining the source snapshot privately.
This is a research gate, not permission to deploy; Go runtime acceptance
for the exact new article artifacts and licensing remain separate.
