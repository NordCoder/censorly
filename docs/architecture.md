# Architecture

## Boundaries
- Compiler (Python): article ingestion, contextual POS/lemmatization, endings, typed lexical graph, WSD, matching policy, reverse index, validation. Local SQLite and model data are offline dependencies.
- Server (Go): immutable private puzzle imports, authoritative gameplay, sessions, hints, history, publication and persistence (PostgreSQL). No Python calls on guesses.
- Web (React): public masked segments and revealed tokens only. No raw hidden text, answer index, source URL or lexical IDs before completion.
- Contracts: versioned private artifact JSON Schema and public OpenAPI. Shared fixtures verify normalization.

## Decisions
Use a modular monolith, REST, same origin in production, offline CLI. No Redis, message broker, graph DB or runtime LLM initially. A puzzle revision is immutable; sessions must reference that revision. PostgreSQL JSONB for artifacts; relational tables for sessions and guesses. Deployment will be a Go binary serving static React assets plus PostgreSQL.

Matching: exact/inflection first; typed synonym, cross-POS, derivation and entity aliases only; no arbitrary graph closure or associative similarity. Context chooses the meaning of each occurrence, not the user's intended meaning. Low confidence falls back to reliable forms. Evaluate multilingual-e5-small against a curated WSD benchmark before adoption. Multiword aliases require explicit token-group handling, to be specified in stage 07.

Visibility: configurable POS rules; punctuation and whitespace preserved. Russian endings and postfixes are separately analyzed; English inflection suffixes use language rules. Offsets in private artifacts are half-open Unicode code point ranges. The public DTO should expose already-sliced segments.

## Normalization v1
For reproducibility, v1 lowercases ASCII A-Z, Russian А-Я and Ё only; maps ё to е; maps U+2010/U+2011/U+2013/U+2014 to ASCII hyphen; collapses ASCII whitespace plus NBSP, then trims. All other code points are preserved. No general Unicode casefold/NFC yet. Extend via a versioned contract and fixtures if needed for mixed-language text. Never normalize the displayed article.
 
## Artifact v1
Token IDs are dense zero-based positions; ranges are ordered, non-overlapping and within a token; answer keys are normalized and point to existing token IDs. All hidden tokens require an exact normalized answer entry. Title tokens cannot be hint targets. At least one title token is hidden. JSON Schema checks structure; compiler validation checks cross-field invariants. This is a draft foundation contract; revision/source/license metadata is required. Final import, exact answer grouping and public DTO security tests are subsequent stages.

## Security
Same-origin API, no permissive CORS; no real user data in this stage. Secrets via environment. Production will require HTTPS, secure cookies, rate limiting, idempotency, transactional session writes, request limits and spoiler-safe logging. No production deployment until those exist.
