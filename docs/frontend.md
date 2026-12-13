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
