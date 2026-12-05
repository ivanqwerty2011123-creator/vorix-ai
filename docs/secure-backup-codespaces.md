# Private Veltrix backup in Codespaces

This procedure creates an encrypted preliminary backup, without modifying either production database or committing customer data.

## Prerequisites

- A private, trusted Codespace for the repository, with no untrusted extensions or shared terminal.
- PostgreSQL client 18 or newer, Python 3.11 or newer and GnuPG.
- The owner has access to Render's **Connect → External** PostgreSQL URL. Never share it in chat, paste it into a shell command, or put it in GitHub files/secrets for this procedure.

Run the following command from the existing repository terminal. It fetches the reviewed branch and executes the helper from a temporary file without changing the working tree. Inspect the helper before execution if the branch changes.

```bash
git fetch origin veltrix-secure-backup-helper && (umask 077; f=$(mktemp /tmp/veltrix-backup.XXXXXX) || exit 1; trap 'rm -f "$f"' EXIT; git show 30a2c6241238242a05604b769dcde7e5d822f517:secure_backup.py > "$f" && python3 "$f")
```

When prompted, paste the complete external database URL into the hidden prompt. Set a unique backup encryption passphrase of at least 16 characters, and repeat it. Save the passphrase in a trusted password manager, separately from the archive.

Expected output: `BACKUP OK: encrypted archive verified; 21 tables.` The helper checks the archive inventory and verifies decryption; this does not prove a database restore succeeds.

Copy the encrypted archive to owner-controlled durable storage, outside GitHub. Codespaces storage is not a permanent backup. Stop the Codespace after use to avoid consuming additional quota.

## Before production cutover

Confirm the personal-data processing and destination region are acceptable. Rehearse restore with synthetic data; freeze writers and drain old instances; make and retain a final encrypted backup; restore into the empty target atomically; compare every row while writes are disabled; validate TLS, permissions, authorization and worker behavior before switching. Retain the original database until validation is complete. Do not enable public registration or payments on the basis of the preliminary backup alone.

Never publish the database URL, the passphrase, decrypted archive, or customer data. No production changes are performed by this document.
