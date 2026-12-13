# Current default: native word formation

See [wordformation.md](wordformation.md) for the v3 default (inflection and derivation only). The original semantic pipeline below is retained for explicit legacy experiments. Add `--matching-mode semantic-legacy` to all legacy commands using `--policy`, `--answer-contrast` or `--e5-model`.

# Stage 07 — puzzle compilation

Offline pipeline: Wikipedia lead (or local snapshot) → independent title/body
morphology → occurrence WSD → typed match candidates → reverse index →
validated immutable artifact. No Python or Wikipedia calls during gameplay.
The v1 schema is backward-compatible: source.url and compilation metadata
are optional for old fixtures, emitted for new artifacts. The metadata
records source text SHA-256, dictionary fingerprints, model versions and
options and a fingerprint of the full matching policy. Output file SHA-256 is printed separately; it includes all data.

```sh
censorly fetch-article --lang ru --article Город --user-agent 'CensorlyCompiler/0.1 (contact: YOUR_EMAIL)' --output data/ru.json
censorly compile --matching-mode semantic-legacy --db data/lexicons/full.sqlite --schema contracts/puzzle.schema.json --policy config/matching-policies/default.json --input data/ru.json --output artifacts/ru.puzzle.json --answer-contrast
censorly validate artifacts/ru.puzzle.json --schema contracts/puzzle.schema.json
```

Install language models and full lexical database first (see morphology,
lexical-data and quality docs). Optional --e5-model / --cache enable
local E5. --answer-contrast explicitly enables the measured experimental
matcher. Supplemental dictionary edges and lemmatized Lesk remain off.
--no-endings disables ending hints. Batch uses a JSON array of relative
snapshot paths and an output directory; each artifact is written
atomically without overwriting existing files. Batch is sequential,
fail-fast, and earlier successful files remain if a later job fails.

Wikipedia uses Action API parse section 0, explicit oldid or returned revid;
keeps complete lead paragraphs and removes reference marks, tables,
hatnotes, figures and navigation. Source attribution includes a revision
link (authors via revision history) and CC-BY-SA-4.0 for article text;
verify exceptions and source terms before publishing. Snapshot bytes
are the reproducible input, because transcluded templates can change
even when oldid is fixed. Request time and size are bounded. Supply
a descriptive User-Agent with contact details. See:
https://www.mediawiki.org/wiki/API:Parse
https://foundation.wikimedia.org/wiki/Policy:Wikimedia_Foundation_User-Agent_Policy

Title is a contiguous token prefix separated by two newlines. Every
hidden token has its exact normalized surface in the index. Hints are
restricted to hidden body tokens, and the later server must reveal only
the specific hinted token, not all matches. Foreign tokens use exact
surface matches only. USA/США and full country name anchors permit
explicit multiword aliases to reveal a span; ambiguous "America" is
accepted as a guess but not used as an automatic target anchor.
General Wikidata entity linking and arbitrary phrase recognition are
not implemented. All artifact fields including source metadata are
private until completion; the Go public DTO must exclude them.

Default limits: 20 body tokens, 5000 total tokens, one million postings.
No automatic article difficulty scoring or daily scheduling yet.
CI compiles authored local fixtures using real dictionaries and NLP;
live Wikipedia acquisition is an explicit manual workflow or stage 07
branch smoke test. Network failures are reported separately and do not
invalidate the offline tests. The E5 smoke compiles both local fixtures
with checksum-verified model assets. Do not upload private artifact contents
to public CI or expose them to the frontend. Linguistic recall and
licensing remain release prerequisites; the compiler is functional
infrastructure, not a quality certification.


## Structured sections and initial visibility

The snapshot CLI now includes article sections by default (`--lead-only`
keeps the previous introduction-only mode). The original h2–h6 hierarchy is
recorded as Unicode offsets in the snapshot; bibliography, notes and
navigation sections are excluded. Section blocks count toward the existing
word/character limits; no incomplete final heading is emitted. The compiler
converts headings into optional half-open token ID ranges (`sections`) and
validates their boundaries. Old snapshots/artifacts without ranges remain
valid. Both server implementations expose only range coordinates and public
masked tokens, not private heading text.

Initial visibility requires both a closed-class POS and membership in the
closed-class lexical inventory. Content words no longer become visible
merely because a model guessed DET, PRON, AUX or PART. The compiler also
protects known inflections of each hidden title word throughout the body.
The inventory is conservative, so some rare function words may be hidden.
Existing articles need to be refetched from their original revision for
heading metadata and recompiled to adopt this policy. No runtime database
migration is required. Replacing a published artifact still creates a new
revision; old sessions are retained but are not automatically transferred.


### Initial visibility v3

In article bodies, known Russian ordinal adjectives (OpenCorpora Anum),
English ordinals, and a small closed lexical inventory of generic
determiners such as "самый", "другой", "любой" and their inflections are
visible by default. Content adjectives and multi-digit years remain masked.
The additional body rule is disabled for title analysis; hidden title forms
still override it throughout the article. This is a compilation policy
change, so existing artifacts require recompilation.

History navigation is a presentation feature independent of compilation.
The server sends only already revealed matching token IDs (including
previously opened matches); no private answer keys are sent. The UI
highlights all occurrences and steps in document order without wrapping.
Existing sessions are compatible and require no migration.

## Active Russian-only CLI

`fetch-article` defaults to Russian Wikipedia and accepts only `--lang ru`. Native `compile` and `compile-batch` reject English snapshots before opening the lexical database or publishing artifacts. Explicit semantic-legacy experiments and existing artifact validation remain available for historical compatibility. The native matcher and v1 runtime contracts are unchanged in this transition.
