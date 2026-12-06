#!/usr/bin/env bash
# Upload only an encrypted archive, never credentials or raw database files.
set -euo pipefail
umask 077
[[ $# == 1 ]] || { echo "Usage: backup_upload.sh VERIFIED_BACKUP_DIRECTORY"; exit 1; }
dir="$(realpath -e -- "$1")"
root="$(realpath -e -- "$HOME/veltrix-backups")"
[[ "$dir" == "$root"/veltrix-* && -d "$dir" && -O "$dir" && "$(stat -c %a "$dir")" == 700 ]] || exit 1
[[ ! -L "$1" ]] || exit 1
for f in veltrix.backup SHA256SUMS archive.list; do
  [[ -f "$dir/$f" && ! -L "$dir/$f" && -O "$dir/$f" ]] || exit 1
done
# Restrict checksum input to the expected single local archive.
[[ "$(cat "$dir/SHA256SUMS")" =~ ^[0-9a-f]{64}[[:space:]][[:space:]]veltrix\.backup$ ]] || exit 1
(cd "$dir" && sha256sum -c SHA256SUMS)
[[ "${VELTRIX_BACKUP_ENCRYPTED_HOST_ACK:-}" == 1 ]] || { echo "Confirm the trusted host and encrypted local storage first"; exit 1; }
recipient="${VELTRIX_BACKUP_AGE_RECIPIENT:-}"
[[ "$recipient" =~ ^age1[0-9a-z]{58}$ ]] || { echo "A valid age public recipient is required"; exit 1; }
# The rclone remote must be configured privately by the owner, never in the repo.
remote="veltrix-offsite:VELTRIX-backups"
rclone listremotes | grep -Fxq 'veltrix-offsite:' || { echo "Configure the private remote veltrix-offsite first"; exit 1; }
name="$(basename "$dir").tar.age"
tmp="$(mktemp -d "$dir/.upload-XXXXXX")"
trap 'rm -rf -- "$tmp"' EXIT
tar -C "$dir" -cf - veltrix.backup SHA256SUMS archive.list | age -r "$recipient" -o "$tmp/$name"
expected="$(sha256sum "$tmp/$name" | cut -d ' ' -f1)"
rclone copyto --immutable --retries 3 --low-level-retries 3 "$tmp/$name" "$remote/$name"
actual="$(rclone cat "$remote/$name" | sha256sum | cut -d ' ' -f1)"
[[ "$expected" == "$actual" ]] || { echo "Offsite encrypted archive verification failed"; exit 1; }
printf '%s  %s\n' "$expected" "$name" > "$dir/offsite-SHA256.txt"
printf '%s\n' "$(date -u +%FT%TZ)" > "$dir/offsite-verified-at.txt"
printf 'OFFSITE VERIFIED: %s (%s bytes)\n' "$name" "$(stat -c %s "$tmp/$name")"
# No retention deletion until owner approves policy. Keep local encrypted-disk copy.
