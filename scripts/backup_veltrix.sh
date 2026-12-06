#!/usr/bin/env bash
# Linux, PostgreSQL client AND server binaries >=17. Never run as root.
# Production: configure PGHOST, PGPORT, PGUSER, PGDATABASE, PGSSLMODE,
# PGSSLROOTCERT and PGPASSWORD (or a private .pgpass) outside the repository.
set -euo pipefail
umask 077
if command -v pg_config >/dev/null; then export PATH="$(pg_config --bindir):$PATH"; fi
[[ "$(id -u)" != 0 ]] || { echo "Run as an unprivileged user"; exit 1; }
[[ -z "${PGSERVICE:-}" && -z "${PGHOSTADDR:-}" ]] || { echo "Remove alternate connection settings"; exit 1; }
[[ "${PGPORT:-5432}" == 5432 ]] || { echo "Use a direct or session-mode connection on port 5432"; exit 1; }
if [[ "${1:-}" == --fixture ]]; then
  [[ "${PGHOST:-}" == /var/run/postgresql && "${PGDATABASE:-}" == smoke && "${PGUSER:-}" == smoke ]] || exit 1
elif [[ $# == 0 ]]; then
  [[ "${PGDATABASE:-}" == postgres && "${PGSSLMODE:-}" == verify-full && -r "${PGSSLROOTCERT:-/nonexistent}" ]] || { echo "Verified TLS and postgres database required"; exit 1; }
  if [[ "${PGHOST:-}" == db.aacluhobyrelcrnvostp.supabase.co ]]; then
    [[ "${PGUSER:-}" == postgres ]] || exit 1
  else
    [[ "${PGHOST:-}" =~ ^aws-[0-9]+-[a-z0-9-]+\.pooler\.supabase\.com$ && "${PGUSER:-}" == postgres.aacluhobyrelcrnvostp ]] || { echo "Unexpected project or connection host"; exit 1; }
  fi
else
  exit 1
fi
root="$HOME/veltrix-backups"
[[ ! -L "$root" ]] || exit 1
mkdir -p "$root"
[[ -O "$root" && "$(stat -c %a "$root")" == 700 ]] || { echo "Backup folder must belong to you and have mode 700"; exit 1; }
case "$(realpath "$root")/" in "$(pwd -P)/"*) echo "Backup directory must be outside the current workspace"; exit 1;; esac
dest="$(mktemp -d "$root/veltrix-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXX")"
temp="$(mktemp -d /tmp/veltrix-restore-XXXXXX)"
localpg() { env -i PATH="$PATH" HOME="$HOME" LC_ALL=C "$@"; }
cleanup() {
  localpg pg_ctl -D "$temp/data" -m immediate stop >/dev/null 2>&1 || true
  rm -rf -- "$temp"
}
trap cleanup EXIT
# One consistent logical snapshot; never write to the source database.
pg_dump --no-password --format=custom --no-owner --no-acl --strict-names --table='public.veltrix_*' --file="$dest/veltrix.backup"
pg_restore --list "$dest/veltrix.backup" > "$dest/archive.list"
# Verify a real restore into a fresh isolated cluster with no TCP listeners.
localpg initdb -D "$temp/data" -A trust --no-locale >/dev/null
localpg pg_ctl -D "$temp/data" -l "$temp/server.log" -o "-h '' -k $temp -p 55439" -w start >/dev/null
localpg createdb -h "$temp" -p 55439 verify_backup
# The production RLS policies refer to this role. Recreate it without login or grants, only inside the disposable cluster.
localpg psql -X -v ON_ERROR_STOP=1 -h "$temp" -p 55439 -d verify_backup -c "CREATE ROLE veltrix_preflight NOLOGIN" >/dev/null
localpg pg_restore --exit-on-error --no-owner --no-acl -h "$temp" -p 55439 -d verify_backup "$dest/veltrix.backup"
count="$(localpg psql -X -At -v ON_ERROR_STOP=1 -h "$temp" -p 55439 -d verify_backup -c "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND left(tablename,8)='veltrix_'")"
[[ "$count" == 21 ]] || { echo "Unexpected restored table count: $count"; exit 1; }
if [[ "${1:-}" != --fixture ]]; then
  rls="$(localpg psql -X -At -v ON_ERROR_STOP=1 -h "$temp" -p 55439 -d verify_backup -c "SELECT count(*) FROM pg_tables WHERE schemaname='public' AND left(tablename,8)='veltrix_' AND rowsecurity")"
  [[ "$rls" == 21 ]] || { echo "Unexpected restored RLS count: $rls"; exit 1; }
fi
(cd "$dest" && sha256sum veltrix.backup > SHA256SUMS && sha256sum -c SHA256SUMS)
printf 'RESTORE VERIFIED: %s application tables\n' "$count"
printf 'Private backup: %s\n' "$dest/veltrix.backup"
# Keep the dump off GitHub/CI artifacts. Copy it to encrypted private storage.
