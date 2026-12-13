# Stage 08 — Go gameplay backend

PostgreSQL is the authority for immutable puzzle publications, anonymous
sessions and their action history. An artifact is imported by an operator,
never via a public upload endpoint. Each language/date has a single
immutable publication; the original JSON byte checksum makes identical
imports idempotent and changed content a conflict. Dates use UTC.

```sh
docker compose up --build -d
docker compose cp artifacts/ru.puzzle.json server:/tmp/ru.puzzle.json
docker compose exec server censorly import --date 2026-12-13 --file /tmp/ru.puzzle.json
```

Local development: set DATABASE_URL and COOKIE_SECURE=false for HTTP;
production defaults to Secure HttpOnly SameSite=Strict cookies. Set
PUBLIC_ORIGIN to the external HTTPS origin behind a reverse proxy.
The anonymous cookie is a bearer credential; only its SHA-256 is stored.
There is no account login or cross-device sync yet. A session is resumed
per cookie and publication. Future dates cannot be started or listed.

API: GET /api/v1/archive?lang=ru; POST /api/v1/sessions with language
and optional date (default today); GET /api/v1/sessions/{id};
POST /api/v1/sessions/{id}/guesses with requestId and guess;
POST /api/v1/sessions/{id}/hints with requestId; GET /api/v1/stats.
Use a fresh random requestId per action and reuse on network retry.
Requests are serialized via PostgreSQL row lock; repeated request IDs
return current state without adding an event, mismatched reuse conflicts.
Repeated normalized guesses do not increment the guess count. A hint
reveals one eligible body token (first remaining, at most three).
Victory requires all hidden title tokens; afterwards the article and
source are available. Progress counts retain actual guessed/hinted tokens.

Public views contain mask strings, never private token lemmas, source or
answer index before victory. The server independently validates imports,
including code point ranges and exact answer coverage. It does not expose
arbitrary files through API. Guesses have bounded length; bodies are
limited to 8 KiB; session actions capped at 60/minute and 1000 total.
Origin checks and cookie ownership protect state. Health is liveness;
without DATABASE_URL gameplay returns 503 for development smoke only.

Known limitations: per-session limits are not global anti-abuse limits;
production requires edge/IP throttling, TLS, backups and retention policy.
Immutable artifacts are decoded on cache miss only. The bounded in-process
LRU stores at most eight puzzles and 16 MiB of encoded-size budget; actual
heap use is larger. Oversized artifacts are not cached. No neural inference
or graph traversal occurs. Measure latency and memory before release.
Stats are aggregate totals for the anonymous owner, not streaks or
leaderboards. PostgreSQL CI covers persistence, concurrent idempotency and the HTTP flow
with separate anonymous users.
