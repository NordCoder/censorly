# Censorly Russian-only v4 — Sites release handoff

**Status: release candidate source, NOT approved for deployment.** The branch
is `platform/chatgpt-sites`. Select and verify a full commit SHA before
building. Keep the existing Censorly Site and D1 binding; never provision a
replacement project or use the LifeOS database. No live operations are part
of this source change.

## Scope and evidence

- Russian-only UI/native compiler; legacy English rows remain readable.
- Offline materialized family lexicon, exact/known-paradigm fallback, v1/v2
  artifact readers, title/hint protection, section metadata.
- IndexedDB public snapshot and FIFO; D1 revision replay and lineage.
- Last known full native materialization before later changes: 3,533,815
  form rows, 22/22 required positives, 16/16 required negatives. These are
  historical measurements, not certification of the current commit.
- Current quality gates include separate homonym descendants and actual
  matcher fallback. Their results and long-article acceptance are pending.
- GitHub Actions have repeatedly returned failed jobs without logs/steps.
  The cause is not confirmed. No claim that current CI is green.
- Local isolated JS checks exercised selected code, not a full D1/browser
  environment. Require actual tests below.

## 1. Dedicated build environment

Use a fresh checkout of the exact reviewed SHA on the existing branch.
The preflight rejects unexpected untracked files and local dotenv files
(including ignored Vite env files); only the generated Sites npm lock is allowed.
Use Node 24, Python 3.12+, Go 1.25, isolated local dependencies. Keep
production credentials out of the build environment.

```sh
python -m pip install -e './apps/compiler[dev,nlp]'
python -m pip install https://github.com/explosion/spacy-models/releases/download/ru_core_news_sm-3.8.0/ru_core_news_sm-3.8.0-py3-none-any.whl
python -m pip install playwright==1.51.0
python -m playwright install --with-deps chromium
npm ci --prefix apps/web --no-audit --no-fund
npm install --prefix sites --no-audit --no-fund
```

Record the generated Sites npm lock and Python package versions privately.
The Sites lock is not yet a checked-in reproducibility guarantee. Build
the full native graph and family DB using the exact pinned sources and
hash checks in `.github/workflows/wordformation.yml`. Do not distribute
the full database or generated private indexes. Review source licenses
and attribution before making the Site public.

## 2. Real article and quality acceptance

The example `datasets/quality/wiki-family-v4.json` contains candidate
revision IDs whose titles must be verified via the MediaWiki API. Do not
assume those revisions are valid. Prepare a reviewed sample manifest with
3–12 distinct actual revisions, including long sectioned Russian articles
and explicit occurrence probes. Preserve it and the exact local snapshot
lock. Use a descriptive User-Agent with contact information.

```sh
python scripts/accept-family-release.py --db /secure/family.sqlite \
  --sample-manifest /secure/reviewed-samples.json \
  --snapshots /secure/snapshots --fetch --output /secure/first-acceptance.json
```

An acceptance failure is a blocker; fix the defect rather than relabeling
cases, removing valid answers, or shortening the suite. Historical holdouts
need manual review (some old homonym labels use a different policy).
The report records the full matcher, exact answer relation, resource
limits, and repeated compilation. It is not a review of every game.

## 3. Local release preflight

The local preflight is an alternative execution path, not a CI bypass.
It requires the actual existing Censorly project ID, exact commit and
reviewed snapshots. It runs Python, Go, web, Sites, actual local workerd/D1,
Chromium browser tests, and full family acceptance. The archive is emitted
only when all required phases and the lexical/article gate pass. It
compares the exact bundle bytes before/after tests and checks an explicit
file allowlist, hosting manifest, migration journal and SQL bytes.

```sh
python scripts/sites-release-preflight.py \
  --commit "$REVIEWED_SHA" --project-id "$CENSORLY_SITE_PROJECT_ID" \
  --family-db /secure/family.sqlite --snapshots /secure/snapshots \
  --sample-manifest /secure/reviewed-samples.json \
  --output /secure/censorly-release-attempt-01
```

Run on a dedicated host with loopback port 8080 free. Do not run against
production. The report and logs are local and may contain private
diagnostics; do not attach indiscriminately to public CI. The Go test
command does not provision PostgreSQL; full reference-runtime integration
and container CI remain separate gates. The package uses the documented
dist/ prefix; confirm actual upload convention in the deployment
environment. The script does not invoke any Sites APIs.

## 4. Production migration and publication (Work agent)

Only after the preflight passes, verify the existing Site identity,
platform ingress/authentication, backup/restore capability and actual
resource quotas. Record the current live build SHA and active artifact
hashes. Back up the entire D1, including historical puzzles and sessions.
Apply only unapplied migrations via the platform mechanism; the new
additive migration is `0003_session_replays.sql`. Do not recreate tables,
change other Sites, or manually re-run applied migrations. Deploy the
verified archive and check health/readiness and real browser access.

Keep old v1 artifacts active initially. Test a controlled task with
V2 and revision replay; verify owner isolation, hint locking, duplicates,
lost responses, old-session retry, win retention, archive, stats, and
rollback to prior content. Verify mobile Safari separately.

Recompile every existing Russian article from its own saved original
revision or verified immutable source snapshot (not the latest article
by title). Preserve the date slot and catalog number. Record old active
SHA-256, source revision, new SHA-256, policy/fingerprint, bytes and logical
postings. Use `--target sites --compact --index-format grouped` only with
a V2-capable Worker and passing quality gates. If expanded is smaller,
v1 is also permitted. Never drop answers or publish a partial failed
batch. Review all candidates before publication. Replace each slot with
the explicit active-hash CAS; if another operator changed it, stop and
reconcile instead of overwriting. Preserve legacy EN data.

## 5. Rollback and sign-off

Restoring old artifact bytes via the authenticated replacement endpoint
creates a fresh activation, with lazy progress replay for the same
article. Retain the previous bundle, D1 backup and old private artifacts.
A downgrade to an older Worker must not be attempted while V2 artifacts
are active or newer session semantics are unverified; restore/test
compatibility first. Do not undo a migration by deleting session lineage.
No automatic downgrade/restore of production data.

The release report should include exact source SHA, package SHA,
migration state, tests, native family fingerprint, per-article
publication outcomes, live build and readiness, rollback evidence,
manual licensing review and remaining limitations. A local
`package_ready=true` is necessary but not sufficient for live sign-off.
