#!/bin/sh
set -eu
# Run from repository root with production env file path and destination.
[ "$#" -eq 2 ] || { echo "usage: sh scripts/backup.sh ENV_FILE DEST.dump" >&2; exit 2; }
envfile=$1
dest=$2
umask 077
[ ! -e "$dest" ] || { echo "backup destination exists" >&2; exit 1; }
tmp=$(mktemp "${dest}.XXXXXX")
trap 'rm -f "$tmp"' EXIT HUP INT TERM
docker compose --env-file "$envfile" -f compose.production.yaml exec -T db pg_dump -U censorly -d censorly -Fc > "$tmp"
test -s "$tmp"
# Hard-link publication is atomic and refuses to replace an existing backup.
ln "$tmp" "$dest"
echo "Backup created: $dest"
