# Censorly for ChatGPT Sites

Separate platform port. The Go/PostgreSQL app is unchanged and remains the
reference implementation. React/Vite and the Python offline compiler are reused
without changes. Sites serves the same /api/v1 gameplay routes from an ES module
Worker, stores puzzles and anonymous sessions in D1, and embeds the Vite JS/CSS
in the Worker bundle (no static hosting service or runtime package installation).

## Build and test

Node 24. From repository root:

```sh
npm ci --prefix apps/web
npm install --prefix sites
npm --prefix sites test
export CENSORLY_SITE_PROJECT_ID=appgprj_YOUR_ACTUAL_CENSORLY_SITE_ID
npm --prefix sites run build
npm --prefix sites run test:runtime
tar -czf /tmp/censorly-sites.tar.gz -C sites dist
```

Build requires a real-format project ID, uses a generated hosting manifest and
embeds public UI assets only. CI uses a deliberately synthetic ID. Do not deploy
the CI artifact unchanged. The production upload archive contains `dist/server/index.js`,
`dist/.openai/hosting.json`, and the SQL and journal under `dist/.openai/drizzle`.
Preserve the `dist` prefix and hidden files. Sites finds the Worker at
`dist/server/index.js` and picks up migrations from `dist/.openai/drizzle`. There is no MCP registration, R2 or LifeOS dependency.
Create a separate Censorly Site with its own D1 binding CENSORLY_DB; never use
the LifeOS/Telegram project ID or database. Do not reapply migrations manually
on an existing installation. Confirm actual Sites provisioning/manifest
requirements through the deployment environment before publishing.

## Deployment and publication

Use the Sites-capable Work/deployment environment to create/provision a new
Censorly project and its D1 resource. Select private access initially for a
functional preview. Build again using the real project ID, apply the migration
through the platform's supported mechanism, and deploy the bundle. Configure
CENSORLY_ADMIN_TOKEN in server secrets: a randomly generated 64-character
lowercase hex value (openssl rand -hex 32). Never commit the secret, put it in
a frontend build variable, paste it into URLs, or share it through logs.
Admin access is independently gated by the bearer secret; ordinary gameplay
uses Secure HttpOnly SameSite=Strict anonymous cookies. A private Site also
requires the platform's own access/ingress mechanism. This branch does not
provision resources, change Site settings or deploy to a live project.

Compile real puzzles locally via docs/compiler.md. Run Python schema validation
and the Sites `decodePuzzle` loader from `sites/game.mjs` before scheduling an
immutable import. A tokenizer can emit an abbreviation as a single token with
embedded whitespace. The Sites and Go loaders reject these tokens, even if the
artifact passes the compiler schema. Select another article if this happens.

Publish an artifact through
the authenticated administrative endpoint, using an HTTPS client that also
satisfies platform ingress requirements. For service access to an owner-private
Site, send the configured Sites credential as `OAI-Sites-Authorization: Bearer …`
and send the independent admin credential as `Authorization: Bearer …`.

```sh
# Set SITE_URL and CENSORLY_ADMIN_TOKEN securely in the operator environment.
curl --fail-with-body --request POST \
  --header "Authorization: Bearer $CENSORLY_ADMIN_TOKEN" \
  --header "Content-Type: application/json" \
  --data-binary @/secure/ru.puzzle.json \
  "$SITE_URL/api/v1/admin/import?date=2026-12-13"
```

Do not include real tokens in shell history or deployment chat logs. Prefer
a protected curl config or authorized deployment client where available.
HTTP import accepts the exact compiler JSON, preserves bytes and SHA-256,
and is idempotent on identical content; a changed date/language revision
returns 409. Future dates appear automatically at UTC midnight.

Check /api/v1/health and /api/v1/ready; verify a new session, reopen it,
submit guesses, use hints, confirm victory and source attribution. Ensure
an unauthenticated admin call cannot publish, no raw puzzle is returned,
and a separate browser cannot access another session. Before public
visibility, review dictionary/Wikipedia licensing and the actual Sites
ingress, resource limits and abuse controls. For long puzzles, fetch paragraphs from the full source with
`fetch-article --full-article --max-words 3650 --max-chars 48000` and compile
with `--max-tokens 9000 --compact`. Verify the resulting word count and load the
artifact with the Sites validator before importing.

For an editorial correction, explicitly pass `&replace=<active-artifact-sha256>`
with admin authentication. This selects the new artifact only if the expected
hash still matches. Existing sessions retain their original puzzle ID and
state, and repeating a successful replacement is idempotent. Standard imports
remain immutable. The archive exposes scheduled dates without article titles
or puzzle data.

Verify private Site access
from the chosen operator client; no assumption that a bearer alone bypasses
platform access. This is intentionally a deployment-ready candidate, not
evidence of live Sites compatibility.

## D1 implementation

SQLite STRICT tables, immutable per-language/date publication. The 8 MiB
artifact limit is specific to this port; data is split into 256 KiB raw
chunks encoded as base64 to stay below common D1 row limits. Batch insert
is atomic. Every cache miss reconstructs and verifies SHA-256 before
independent artifact validation. The cache is bounded to four puzzles
and 4 MiB encoded-size budget; it is best effort, not persistent.
Session mutations use a revision-checked atomic UPDATE and bounded retry;
request IDs and duplicate guesses have Go-equivalent semantics. The
session JSON is capped at 1.5 MB. No Python, Go process, PostgreSQL,
external model call, background scheduler, or platform MCP is required.

Runtime tests use Miniflare/workerd and real D1 emulation, not an actual
OpenAI deployment. Platform quotas and public exposure settings must be
checked on the actual Site; per-session rate limits do not stop creation of
many new anonymous sessions. For initial preview keep the Site private.
D1 backup/export and restore must use the platform's supported operations.
No production migration or backup of LifeOS data is performed.

The Sites CI also runs the existing Censorly Chromium desktop/mobile suite
against the exact bundled Worker with D1. No duplicated frontend or separate
Sites UI is maintained. Local browser testing uses loopback HTTP (a secure
context for Chromium); live Sites must use HTTPS. The acceptance artifact
contains only synthetic fixture screenshots and the synthetic-ID build.

## Sites v3: numbered catalog and targeted hints

Apply migration 0002_catalog on the existing D1. It assigns numbers separately
for RU and EN to all existing date slots, including formerly scheduled puzzles.
New slots get the next number atomically; revisions retain the number. No
puzzles or sessions are deleted. The legacy administrative date remains an
internal immutable slot key for compatibility; it does not gate access.
GET /api/v1/archive returns all catalog entries and per-cookie progress for
the active revision. POST /api/v1/sessions accepts language and number (legacy
date also works), or defaults to an unfinished puzzle. Previously won old
revisions remain stored; a replacement has its own progress as before.

Hints now require tokenId and requestId. All hidden title tokens, same
normalized title surface/lemma occurrences, and any body token sharing an
accepted answer with a hidden title token are locked. This is intentionally
conservative: no arbitrary association or transitive graph closure. The public
view exposes boolean hintLocked/hintAvailable, never the lexical reason or
answer. A rejected hint is free; a valid hint reveals exactly the selected
token. Existing progress, including historical hints, is not retroactively
removed. The React composer stays editable during a request and preserves the
next draft; retries retain the original request ID. Physical iOS keyboard
behavior needs device acceptance; Chromium tests verify focus continuity.


## Sites v4: action hot-path optimization

The immutable public token metadata (masks, letter counts, lock and hint
eligibility) is derived once per cached puzzle, with the same private
artifact validation and checksum checks on cache misses. No dictionary
lookups or NLP run during the game.

GET and start responses include the authoritative D1 session revision.
POST guesses/hints optionally accepts `?since=<revision>`. If precisely
one matching event follows that revision, and the game is not won, it
returns a delta with the new event, revealed tokens and current counters.
A replay after a lost response returns the same delta without another
write. Old clients, stale tabs, non-adjacent revisions and victory receive
a full snapshot. The client falls back to GET on reconciliation errors.
The third hint disables remaining hint targets locally and in full views.
No hidden answers or private indexes are transferred.

The client retains unchanged token object identities and memoizes article
and word rendering. Session opening resolves the active catalog revision,
resumes/creates a session and reads its state in one transactional D1
batch. D1 remains authoritative; the session JSON storage and CAS mutation
are unchanged. No schema migration, article recompilation or new secrets
are needed for this optimization. Persistent IndexedDB caching, a durable
guess queue and event-log normalization are intentionally deferred.

Successful action responses include `Server-Timing` for read, puzzle,
apply, write, view, and CAS attempts. Workerd may coarsen CPU timings;
measure real client round-trip time separately. CI compares raw JSON bytes
and local Miniflare latency for full and incremental responses on 3,004
synthetic tokens. The benchmark compares two response modes of the new
worker, not live production before/after; do not treat it as a production
latency SLA.


## Sites revision replay (stage 7b)

Apply additive migration `0003_session_replays` before deploying this
Worker. Readiness now checks the lineage table. Historical puzzle/session
rows are retained. The first start on a new publication replays the
latest unsuperseded session for the same owner and catalog slot, provided
provider/language/article title match. Existing sessions are never
overwritten. The source revision and current publication are checked in
the same D1 batch that inserts the successor and lineage record. A
concurrent old action is either included by retrying the replay or
rejected with revision_changed after the predecessor is frozen.
Previously accepted request IDs can still be retried on the old session.

Stats exclude only predecessors with a committed replay link; unrelated
replacement articles have independent histories. Archive status is
still based on the active session and changes when it is first opened.
No eager migration, no retroactive merge of independently started
historical sessions, and no new PostgreSQL behavior in this increment.
A publication of previously used bytes creates a fresh activation ID,
avoiding reuse of old frozen sessions. The active hash still controls
admin CAS and identical active content is idempotent. Historical
artifacts and links remain in D1 for recovery; this increases storage.
The old session is read-only after migration, so old pending requests
are not silently redirected to the new revision. Oversized replay
fails closed without inserting a blank replacement session.


### Cache resource accounting

The immutable puzzle LRU retains the original four-entry and 4 MiB wire
budgets and additionally applies a 16 MiB estimated object-weight budget.
The heuristic charges every answer key, token and metadata allocation,
but counts shared grouped posting arrays once. Oversized entries are not
cached; the request can still use the independently validated puzzle.
The estimate is not a measured JS heap ceiling. Large concurrent cache
misses and live D1 resource quotas still require acceptance testing.
Use the compiler's explicit `--target sites --compact` profile for
pre-publication checks.


## Revision identity and terminal limits

A publication sequence A → B → A recovers the latest unsuperseded
session matching A's exact language, provider and article title, not B's
history. At most 32 historical puzzle identities are inspected; beyond
that, an unresolved search fails closed (revision_search_limit) rather
than starting a blank session. No history is deleted. This is bounded
lazy lookup, not a bulk repair of older independent sessions.

The permanent 1000-action ceiling or 1.5 MB session JSON ceiling now
returns session_limit (409), distinct from the temporary 60-actions/minute
rate_limit (429). Previously accepted request IDs remain idempotent.
A rejected action is not counted, and the existing state is preserved.

## Current v4 release procedure

The existing-project upgrade, gated local build and article replacement
workflow in [the v4 release handoff](../docs/sites-v4-release.md) supersedes
older new-project and no-replay deployment notes above. No production
resources have been changed by the repository release tooling.
