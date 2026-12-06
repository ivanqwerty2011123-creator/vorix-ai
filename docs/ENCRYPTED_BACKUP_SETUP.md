# Activating VELTRIX encrypted offsite backups

Status: NOT ACTIVATED on production. Only synthetic tests may run in CI.

## Owner setup
1. Choose a trusted persistent Linux host with encrypted disk and PostgreSQL 17+ client/server tools, age, rclone, flock and systemd. The free Render web instance and a stopped Codespace are not reliable schedulers.
2. On a separate trusted machine generate an age recovery key using age-keygen. Keep the private key offline, with a second protected copy. Only its public recipient belongs on the backup host.
3. On the host configure rclone remote veltrix-offsite using its official interactive setup. Complete authorization directly with the storage provider. Use a private, restricted destination; never enable public sharing. Create its VELTRIX-backups folder.
4. Configure the database connection locally using the official Supabase dashboard connection details, project CA and verify-full TLS. Keep credentials in the owner's protected local credential store. Do not send passwords, OAuth tokens or recovery keys in chat or commit them.
5. Place the checkout in ~/veltrix-ops. Create private directories ~/.config/veltrix and ~/veltrix-backups, mode 0700. Prepare ~/.config/veltrix/backup.env, mode 0600, with PGHOST, PGPORT=5432, PGDATABASE=postgres, PGUSER, PGSSLMODE=verify-full, PGSSLROOTCERT, VELTRIX_BACKUP_AGE_RECIPIENT and VELTRIX_BACKUP_ENCRYPTED_HOST_ACK=1 after confirming disk security. The existing backup script expects a locally configured database credential.
6. Install the two files from ops/systemd into ~/.config/systemd/user. Reload the user manager and start veltrix-backup.service once. Check privately for RESTORE VERIFIED and OFFSITE VERIFIED.
7. Verify decryption and recovery on the independent trusted recovery host before enabling veltrix-backup.timer. It is scheduled daily at 03:00 UTC, with missed-run catch-up on user-manager startup. Check actual activation and next scheduled time. Host uptime remains required.
8. Keep local and offsite copies under restricted access. Monitor last success, available capacity and recovery-key availability. No automatic deletion is configured. Approve retention separately.

The existing logical dump is retained on the encrypted local disk; only its encrypted archive is sent offsite. The offsite script downloads the encrypted file to verify its SHA-256 without printing archive contents. Recovery must be tested in an isolated database, never on the live service. See BACKUP_RUNBOOK.md for restore scope. No production credentials or real archives belong in public GitHub Actions.

Official references:
- https://supabase.com/docs/guides/platform/backups
- https://rclone.org/drive/
- https://github.com/FiloSottile/age
