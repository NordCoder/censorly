# Release candidate — single-host deployment

The production file is standalone (do not combine it with the local compose file).
Use a tested image identified by digest or an explicitly local immutable tag.
Go and React share an origin; PostgreSQL and the private puzzle data are not
published. The Python compiler remains offline. Production fails closed if
the database is missing, cookies are insecure or the public HTTPS origin is
invalid. A readiness probe checks PostgreSQL, separate from liveness.
An operator still needs a host, domain, TLS certificate, DNS, secure secret
storage, and scheduled backups. No live deployment is performed by CI.

## Deployment

1. Build on a trusted host from a reviewed commit: docker build -t censorly:release-candidate .
2. Copy deploy/production.env.example to a protected location outside the repo,
   chmod 600, and replace the example values. Use openssl rand -hex 32 for the
   PostgreSQL password (same value in both fields). Set the real origin.
3. Run docker compose --env-file /secure/censorly.env -f compose.production.yaml config --quiet
   and then up -d. Never publish the rendered config because it contains secrets.
4. Configure the host nginx using the two examples in deploy/; install a valid
   TLS certificate before enabling HTTPS. Verify nginx -t and reload. The
   app is bound only to loopback; configure the firewall to expose only TLS
   and necessary administration. No trust of arbitrary forwarded IPs.
5. Check GET /api/v1/health and /api/v1/ready. Confirm security headers, cookie
   flags and rate limits through the real proxy. Verify a fresh browser session.
6. Import reviewed private puzzles as below. Keep the artifacts outside the
   web root, repository and Docker build context.

## Publication

The admin CLI imports one immutable date/language per call. Future dates are
automatically available at midnight UTC without a cron job. Compile snapshots
offline with the documented compiler; verify quality, text licensing and
source attribution before import. Import via stdin to avoid copying private
artifacts into the container (see backend documentation for the equivalent
file-based workflow):

    docker compose --env-file /secure/censorly.env -f compose.production.yaml exec -T server censorly import --date YYYY-MM-DD --file /dev/stdin < /secure/puzzle.json

Schedule at least seven reviewed days in advance, for both languages. Do not
overwrite a published revision. In the event of a bad puzzle, take the
service offline if required; a managed withdrawal workflow is not yet built.

## Backup and rollback

Run sh scripts/backup.sh /secure/censorly.env /secure/backups/YYYY-MM-DD.dump
from the repository root. Store encrypted copies off-host, restrict access
and test restore into a separate PostgreSQL database before relying on backups.
The dump contains answers and user sessions. Do not publish it. For rollback,
retain the previous image and an independently verified backup. Stop writers
before restoring, restore into a fresh volume/database, verify migrations and
readiness, then switch the app to it. Never run pg_restore --clean against the
only production database without a verified backup. Current schema version is 1.

## Release gates still required for public launch

- Clarify redistribution/usage terms for RuWordNet and any derived datasets;
  confirm attribution for selected Wikipedia revisions. No claim of legal clearance.
- Human review of real puzzle quality: existing NLP benchmark is small and
  recall remains incomplete. No automatic guarantee of synonym coverage.
- Physical iOS Safari keyboard and accessibility acceptance.
- Real-host HTTPS/proxy and capacity checks; load results on CI are not a SLA.
- Configure retention, backup rotation, uptime monitoring, and incident contact.
- No account sync, leaderboard, arbitrary entity linking or automatic article
  difficulty selection. The initial release is an anonymous daily game.

The production configuration is a single-node baseline, not a high-availability setup.

## Automated release acceptance

CI starts the actual production Compose service with isolated PostgreSQL,
verifies readiness and security boundaries, imports two synthetic fixtures,
plays eight independent concurrent sessions (112 total HTTP requests),
verifies idempotent retry and cookie flags, records latency percentiles,
then backs up and restores puzzles and sessions into a separate database.
The HTTP test manually carries Secure cookies over loopback only; actual TLS
and real browser behavior behind the production proxy need host acceptance.
This small test is a regression smoke, not a capacity limit or SLA.
