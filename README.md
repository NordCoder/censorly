# Censorly

Russian/English censored-article word game. Go owns gameplay; React renders public state; Python compiles private puzzle artifacts offline.

## Stage 01 — Foundation

Requirements: Go 1.25 (minimum 1.23), Node 22.12+, Python 3.12+, Docker Compose (optional).

```sh
make test-go
make test-python
make test-web
make build-web
docker compose up --build
```

Open http://localhost:8080 for the foundation smoke screen. The API exposes GET /api/v1/health. PostgreSQL is provisioned for a later stage; the current server does not use it.

Local development: run `cd apps/server && go run ./cmd/server` and in a second terminal `cd apps/web && npm install && npm run dev`. Vite proxies /api to Go on port 8080.

Compiler contract validation: from the root, install `python -m pip install -e './apps/compiler[dev]'`, then run `censorly validate datasets/fixtures/puzzle-v1.json --schema contracts/puzzle.schema.json`.

See [architecture](docs/architecture.md) and [implementation stages](docs/roadmap.md).

Stage 01 is infrastructure only; no actual NLP, gameplay, authentication or persistent game state is implemented yet. Do not publish private puzzle artifacts to the browser. Direct dependency versions are pinned; generate and commit dependency lockfiles before a production release.
