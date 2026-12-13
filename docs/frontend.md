# Stage 09 — React game

Hand-authored design, inspired by OpenAI's reading surfaces and Todoist / LifeOS compact navigation.
LifeOS design-system.md and semantic theme, typography and spacing tokens were consulted.
The BrowsePage.jsx, MobileNavigation.jsx and Sidebar.jsx components in gpt-driven-lifeos's
feature/lifeos-experience-v2 branch informed grouped mobile navigation and compact rows.
No assets or fonts copied; Censorly has its own smaller native-dialog menu.

Desktop: quiet navigation rail, reading-first workspace, inline censor blocks, narrow history rail,
sticky single-line composer. Mobile: compact header, native dialog bottom sheets, sticky composer
with safe-area padding. System/light/dark preferences, Russian interface with Russian and English
article languages. No decorative dashboard cards, gradients, generated illustrations, or external fonts.

Public API only. No private artifact, lemma or answer index bundled. Game state remains server-authoritative.
Retries reuse request IDs after uncertain transport/server errors. Guesses, hints, history filters, archive,
statistics, victory, source attribution and loading/error/empty states are supported.
Anonymous sessions are restored by server cookie. No fake game or synthetic default data in production UI.

Run with docker compose and import a puzzle using backend.md. Use same origin; Vite proxy is for local
development, with PUBLIC_ORIGIN configured when running through the Vite dev server.
Browser acceptance runs against the actual Go API and PostgreSQL; screenshots use only synthetic fixtures.


## Durable public session journal (Runtime stage 7a)

IndexedDB stores a bounded set of public session snapshots and at most one
pending action per session. A read/write transaction reserves an action
before network submission, preserving the request ID across refreshes and
arbitrating concurrent tabs. Confirmed history clears the journal; retryable
errors retain the same action (including rate limiting). Public projection
uses an explicit nested-field allowlist. No private artifact, answer index,
credentials or hidden token text is stored.

The server remains authoritative. Restore only after start authenticates
the current session ID; don't display another owner's cached view or replay
old token IDs against a new puzzle revision. No speculative offline reveals.
If IndexedDB is unavailable, the in-tab lock and retry still operate and
the UI indicates that durable local saving is unavailable. This is the
first runtime increment; immediate cached startup with server identity
validation, a multi-action queue, and atomic cross-revision progress replay
are separate work.


## Revision replay kernel (Runtime stage 7b)

`replayRevision` in the Sites game engine reconstructs a new state from
committed historical actions without live rate limits. It uses normalized
guesses and the new artifact's answer index, preserves request IDs, order,
timestamps and duplicate semantics, and recomputes revealed coordinates.
A consumed hint stays consumed even if its old target no longer exists.
Hint coordinates transfer only within an identical, unique body block,
with the same token text and offsets, and only if the new token is
eligible and not title-protected. An earned win of the same provider,
language and article title is preserved; unrelated article replacements
return no migration. No old coordinate is copied by numeric ID.

This is the pure replay kernel, not yet wired to D1 session creation.
The next increment must atomically publish a replayed session using
active-revision and prior-session CAS predicates, handle concurrent old
session writes and aggregate statistics without counting migrated games
twice. Do not automatically replay pending browser actions across session IDs.


The Sites D1 integration now lazily creates a successor session on
first opening the replacement article. The historical session is
read-only after a successful replay; its accepted request IDs remain
retryable. A new action sent to the old revision receives
revision_changed and must not be sent automatically to another
session. Reload/open the numbered task to obtain the migrated state.


## Multi-action queue (stage 7c)

The existing IndexedDB session record now stores a FIFO of up to 32 actions;
legacy records containing only pending are upgraded on read without a DB
version change. The pending field remains a mirror of the head. All
append/reconcile operations are read-write transactions. Multiple guesses
can be entered during a network request. Only the head is sent, using its
original request ID and latest confirmed revision; other tabs may send the
same head, which the server handles idempotently. Hints and task switching
remain disabled while work is outstanding. Network/5xx/429 failures pause
the head, and reload restores the queue for explicit retry after server
authorization. Victory drops unsent actions without counting them.

If the Sites server returns revision_changed, the old queue is stopped;
an explicit reopen button discards the listed local stale request IDs and
opens the new revision. Unsubmitted actions are not automatically replayed
against different coordinates. The user can retry pending actions only in
their original session. Storage quota/unavailability falls back to one
volatile queue for this mount, with an explicit warning; a capacity
rejection does not bypass the durable queue limit. Cached views are not
used for unauthenticated offline startup. Cross-tab delivery is at-least-once,
not a globally exclusive network lock; server idempotency remains required.


A permanent session_limit stops the entire local FIFO without consuming
or silently deleting queued requests. The player can explicitly cancel
the remaining requests, retain confirmed progress, and switch tasks.
Temporary rate limits still retain the original retry behavior. The
terminal status is mount-local; a restored queue may rediscover the
server limit once after reopening. No automatic transfer to a new session.
