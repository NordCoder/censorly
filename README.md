# Censorly

Russian censored-article word game (legacy English artifacts remain readable through the server APIs). Go owns gameplay, PostgreSQL
stores immutable puzzles and anonymous sessions, React renders public
state, and Python compiles private puzzle artifacts offline.

## Local game

Requirements: Go 1.25 (minimum 1.23), Node 22.12+, Python 3.12+, Docker Compose.

```sh
docker compose up --build -d
python scripts/frontend-browser-fixtures.py /tmp/censorly-demo
docker compose exec -T server censorly import --date "$(date -u +%F)" --file /dev/stdin < /tmp/censorly-demo/ru.json
```

Open http://localhost:8080. The demo uses explicitly synthetic texts for
local testing only. Real Wikipedia articles are compiled separately; see
[compiler workflow](docs/compiler.md). Never ship private puzzle JSON to the browser.

## Development and operations

```sh
make test-go
make test-python
make test-web
make build-web
```

See [architecture](docs/architecture.md), [roadmap](docs/roadmap.md),
[linguistic quality](docs/quality.md), [backend](docs/backend.md),
[frontend](docs/frontend.md) and [production release guide](docs/release.md).
The release candidate is not a deployed public service. Review licensing,
quality, real-device and operational gates before public launch.

For the Russian-only v4 Sites release procedure, see [release handoff](docs/sites-v4-release.md).
