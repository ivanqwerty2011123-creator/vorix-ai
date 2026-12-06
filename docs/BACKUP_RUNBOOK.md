# Backup and disaster recovery — VELTRIX

Status: backup procedure is prepared; production scheduling and an independently retained encrypted live backup are NOT yet confirmed. The existing PostgreSQL 18 migration backup is not a current backup of Supabase. Never use public GitHub repositories, CI artifacts or chat to store database archives or credentials.

## Required private machine / destination
Use a trusted Linux machine under an unprivileged user, with PostgreSQL 17+ client and server binaries, an encrypted private disk, reliable uptime and separate encrypted off-site backup storage. The machine is not the Render free ephemeral filesystem. Use the Supabase project's actual direct or session pooler connection, port 5432, verify-full TLS and official project CA. Configure PGHOST, PGPORT, PGDATABASE=postgres, PGUSER and PGSSLROOTCERT privately. Store credentials in a private .pgpass (0600), never in code or shell command history. Restrict access to the backup role/credential, and keep the restore encryption keys separately. The script requires the known project identity; review on infrastructure change.

## Schedule (example, not installed)
Run the script once manually on the trusted machine, verify the output RESTORE VERIFIED: 21 application tables and the checksum, and confirm the archive is stored on the encrypted destination. Use the real path to the checked-out script and a private environment file containing non-secret connection parameters. Example user crontab (03:00 local machine time daily):
```cron
0 3 * * * /usr/bin/flock -n "$HOME/.veltrix-backup.lock" /bin/bash -c 'set -a; source "$HOME/.config/veltrix/backup.env"; set +a; /bin/bash "$HOME/veltrix-ops/scripts/backup_veltrix.sh"' >> "$HOME/.config/veltrix/backup.log" 2>&1
```
Create the configuration directory with mode 0700, environment/log files with mode 0600, and backup root with mode 0700. Require encrypted disk before running. Do not copy data into a Git checkout. Review log retention; never log row contents or credentials. Verify the cron service exists and runs when the machine is online. Copy verified archives to independently controlled encrypted storage with restricted access. Confirm the copy and checksum separately. Monitor the last successful copy daily; alert on failure or missed schedule. No automatic deletion until retention, offsite redundancy and legal requirements are approved.

## Scope and verification
The script creates a consistent custom-format logical archive of public.veltrix_* and restores to a fresh temporary local PostgreSQL cluster using a private Unix socket. It verifies 21 tables, 21 RLS-enabled tables for the production mode, and a SHA-256 checksum. The fixture mode is isolated to the CI smoke database. A fixture restore is not a production restore. Database roles/ACLs, external provider credentials, Render secrets and storage outside these tables are not included. Recover those using separately approved private procedures. Use separate recovery credentials for a restored service and never activate old sessions or delivery automatically.

## Suggested operating objectives
Daily backups; proposed RPO 24 hours and RTO 4 hours, not promised until a timed recovery drill. Retention proposal: 7 daily and 4 weekly copies, subject to legal review and storage capacity. Verify recovery monthly on a disposable isolated server; restore authorization and data access controls before opening traffic. Document incident escalation and test a restore before deleting any source. Record timestamps, archive size, checksum verification and restore outcome only.

References: https://supabase.com/docs/guides/platform/backups
