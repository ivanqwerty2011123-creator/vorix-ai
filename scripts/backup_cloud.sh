#!/usr/bin/env bash
set -euo pipefail
umask 077
[[ "$(id -u)" != 0 ]] || exit 1
[[ "${VELTRIX_BACKUP_ENCRYPTED_HOST_ACK:-}" == 1 ]] || { echo "Trusted encrypted host not confirmed"; exit 1; }
[[ "${VELTRIX_BACKUP_AGE_RECIPIENT:-}" =~ ^age1[0-9a-z]{58}$ ]] || { echo "Missing public encryption recipient"; exit 1; }
for cmd in age rclone flock; do command -v "$cmd" >/dev/null || { echo "Missing command: $cmd"; exit 1; }; done
rclone listremotes | grep -Fxq 'veltrix-offsite:' || { echo "Offsite destination not configured"; exit 1; }
# Fail before accessing the database if the destination cannot be reached.
rclone lsf veltrix-offsite: --max-depth 1 >/dev/null
base="$(cd "$(dirname "$0")" && pwd -P)"
root="$HOME/veltrix-backups"
[[ ! -L "$root" ]] || exit 1
mkdir -p "$root"
[[ -O "$root" && "$(stat -c %a "$root")" == 700 ]] || exit 1
exec 9>"$root/.backup.lock"
flock -n 9 || { echo "Another backup is running"; exit 1; }
# Existing script performs a real restore into an isolated PostgreSQL cluster.
output="$(bash "$base/backup_veltrix.sh")"
printf '%s\n' "$output"
path="$(printf '%s\n' "$output" | sed -n 's/^Private backup: //p')"
[[ "$path" == "$root"/veltrix-*/veltrix.backup && "$path" != *$'\n'* ]] || { echo "Missing verified backup path"; exit 1; }
bash "$base/backup_upload.sh" "$(dirname "$path")"
