# Implementation stages

1. Foundation — monorepo, health API, React smoke screen, offline CLI, contracts, shared fixtures, CI and Compose.
2. Lexical foundation — provenance, licenses, lexical SQLite schema, RU/EN dictionary adapters.
3. Morphology — contextual POS, lemmatization, inflection generation, endings, visibility.
4. Matching — typed relations, bounded paths, overrides and negative examples.
5. Context — Lesk, WSD candidate ranking, confidence fallback.
6. NLP stabilization — measured quality against RU/EN positive and negative examples.
7. Puzzle compiler — Wikipedia revisions, article selection, complete artifacts, validation and attribution.
8. Go gameplay — persistence, import, publication, sessions, guesses, hints, statistics and access control.
9. React game — responsive mask rendering, history, input, archive and accessibility.
10. Release — browser E2E, security, performance, deployment and operational runbook.

Quality is prioritized over broad semantic matching. No stage is accepted solely on the basis of a plausible library name; check real coverage and licensing.
