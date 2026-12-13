# Family lexicon RC

```sh
censorly build-family-lexicon --db data/wordformation/native.sqlite --output data/wordformation/family.sqlite
censorly family-lookup --db data/wordformation/family.sqlite пингвиновые
```

A separate versioned SQLite application/schema (family-star-v4.0-rc1).
Native source IDs, external IDs, original spellings, and native edges are
retained. Original UDer spelling is preserved on fresh imports; rebuild
native.sqlite from pinned source files rather than reusing a normalized
old import. Lexemes share only morphology, not graph identity. Families
are source-local same-POS components plus nontransitive star overlays.
Surface forms point to lexemes, not copied per family. Forms distinguish
literal lemma, known paradigm and lexically anchored suffix analogy.

Stable family keys hash policy, source, kind and sorted external IDs.
A logical snapshot fingerprint hashes identity, source provenance,
ordered rows and materialized forms. Build via same-directory temporary
file, foreign-key and integrity checks, atomic replacement. Refuse to
overwrite native or unrelated DBs. Lookup is read-only and needs no NLP.
No global DSU, WSD, semantic aliases, handwritten word pairs or runtime
morphology. Source licenses and versions are retained; do not redistribute
the DB until licensing is reviewed. CI uploads only aggregate diagnostics,
not the DB. Old puzzle compiler remains untouched. Full materialization
quality and build resources must be assessed before promotion.


## Compile with the release candidate

```sh
censorly compile --matching-mode family --db data/wordformation/family.sqlite \
  --schema contracts/puzzle.schema.json --input datasets/fixtures/articles/ru.json \
  --output data/wordformation/family.puzzle.json
```

The mode is opt-in. Lookup expands only families directly associated with
the original normalized surface. It never uses the token's selected lemma,
POS, or a candidate surface as a new family seed. A separate offline
known-dictionary inflection fallback uses all known analyses of the actual
surface, not predicted morphology. Unknown words retain exact matching.
This fallback is not part of the preceding family-only diagnostic metrics.
The existing v1 answerIndex is preserved. The policy hash includes the
lexicon fingerprint; only consulted sources are recorded. Title-related
hint candidates are excluded by direct answer-set intersection. Remaining
visibility/title protection work is tracked for the article compiler stage.
The old derivation mode stays the default. No deployment or runtime changes.


## Article compiler stage

Family mode no longer generates per-token lemma paradigms in the spaCy
analysis pass. The same Russian morphology adapter is reused for offline
known-surface fallback and conservative endings; the legacy mode retains
its original form generation. Title protection uses actual candidate
answer sets, including overlaps with initially visible body tokens.
Protect hints by direct answer-set intersection, never by recursive
closure. The v1 schema is unchanged; the compiler validator enforces the
new visibility policy only for tagged family artifacts.

CLI compilation reports include wall time, stored/compact/gzip bytes,
postings, largest posting, sections and hints; --max-postings exposes
the existing fail-closed limit. Native CI compiles a sectioned synthetic
Russian snapshot in both modes and compares token reconstruction and
section boundaries. This fixture is not a live Wikipedia article.
Real revision snapshots still require separate release acceptance.


## Lossless grouped artifact v2 (opt-in)

The first factorization is an exact posting dictionary, not a second
word-formation engine. Every group stores all surfaces whose accepted
token-ID sets are identical, and a single copy of that set. Overlapping
but different sets are not merged. This also handles exact and inflection
fallback without a separate family graph in the runtime.

Use `--index-format grouped --compact` for an explicit v2 artifact.
Default output remains v1. Go and Sites decode both into the same
internal answer map, sharing group posting arrays. The runtime/public API,
source revisions, hint protections and database layouts remain unchanged.
The v2 logical posting ceiling is one million (even if the wire file is
small); existing Sites raw 8 MiB limit remains. A smaller wire file is
not evidence of proportionally smaller in-memory use. The full-source
workflow reports compact and gzip sizes and verifies exact equality of
the two compiled artifacts. No claim of savings on live Wikipedia
articles until measured. Do not deploy grouped artifacts to older readers.


## Shared artifact boundary (stabilization)

Python validation now checks token characters, Unicode whitespace gaps,
dense title prefix, hidden body, answer lengths/control characters,
visible-token postings and the common Go posting ceiling. The Sites
one-million-posting / 8 MiB limits remain stricter than Go's v1 limits.
Family-tagged artifacts must not expose title answers through eligible
hints or initially visible body surfaces in either runtime loader.
Legacy artifacts without that policy tag retain their existing title
hint policy. Shared malformed fixtures are checked as v1 and v2 by all
three implementations. Canonical compiler output uses integral JSON
IDs; noncanonical numeric spellings such as 1.0 are not guaranteed to
have identical acceptance across JSON decoders.


## Resource-bounded publication (stabilization)

Use `--target sites --compact` for pre-publication enforcement of
8 MiB serialized bytes (including newline) and one million logical
postings. `--target go` checks the Go 32 MiB / five-million limits;
grouped v2 retains its one-million logical limit. Generic is the
backward-compatible default. Limits reject an article rather than
silently deleting valid answers. Both compile and compile-batch stage
artifacts in a temporary directory on the destination filesystem.
A compile failure publishes none of the batch; exclusive hard links
prevent overwrite, with rollback of links on ordinary publication errors.
This is not crash-atomic multi-file publication, and does not publish to
Sites. A failed batch may leave an empty destination directory.


## Release quality and long-article acceptance

`scripts/accept-family-release.py` evaluates the actual FamilyMatcher
(including known inflection fallback), separately reports family-only
results and unchanged historical holdouts, and fails if required cases
miss or unrelated descendants of a homonym match. The mandatory set now
also includes singular воспоминание, and a distinct boundary suite
tests ambiguous лук and substantivized Пингвиновые. Matching evidence
retains family provenance even if a known paradigm independently
matches the same form.

The real-article suite pins three public Russian Wikipedia revisions in
`datasets/quality/wiki-family-v4.json`. First fetch with a descriptive
User-Agent containing contact information, then reuse the local JSON
snapshots and SHA-256 lock for reproducible compilation:

```sh
python scripts/accept-family-release.py --db data/wordformation/family.sqlite \
  --snapshots /secure/acceptance-snapshots --fetch --output /secure/acceptance-first.json
python scripts/accept-family-release.py --db data/wordformation/family.sqlite \
  --snapshots /secure/acceptance-snapshots --output /secure/acceptance-repeat.json
```

The samples use a bounded prefix of complete paragraphs (3650 words,
48000 characters) and require at least 1000 words plus real section
headings. Each is compiled twice; the exact canonical bytes must agree.
The report compares V1/V2 size, logical postings, answer breadth and
validates each admissible format with the real Sites Node decoder.
No pruning to fit the budget and no automatic publication. A failing
article is recorded as such; a lexical-only run cannot certify release.
The manual Native workflow runs this full public suite when
`real_articles` is enabled and repository variable
`CENSORLY_WIKI_USER_AGENT` is configured. Only JSON diagnostics are
uploaded, not source article snapshots or puzzle artifacts. The
historical holdouts still need human review before promotion.

The example Wikipedia revision manifest requires actual title/revision verification.
Use `--sample-manifest` to supply a reviewed pinned corpus and its local snapshot lock.
The local release preflight and sign-off requirements are in [the Sites v4 handoff](sites-v4-release.md).


### RC2 guarded star policy

`family-guarded-star-v4.0-rc2` changes the family relation, so rebuild
the immutable lexicon and all affected artifacts. The previous rc1
fingerprint is not a valid rc2 snapshot. The schema itself is unchanged;
old already-published game artifacts remain readable. See the audit
document for the structural ambiguity guard and its limits. Promotion
requires real-source tests, including the unchanged negative boundary
cases; the new policy is not automatically certified by synthetic tests.


### RC3 exact endpoint policy

The current candidate is `family-guarded-endpoints-v4.0-rc3`.
It replaces component stars with guarded pair neighborhoods and
bounded, source-native endpoint evidence (two category conversions
with at most one central same-POS edge, corroboration for same-POS
endpoint chains, and directed forks). Rebuild the lexicon; fingerprints
and compiled artifacts from RC2 are not evidence of RC3 acceptance.
Existing runtime wire formats remain unchanged. Actual release
promotion depends on CI and the unchanged required cases.
