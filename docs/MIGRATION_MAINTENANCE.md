# Database migration maintenance mode

Default off. Set `VELTRIX_MAINTENANCE_MODE=1` only during an agreed maintenance window.
The new process rejects every application API except health with HTTP 503,
including VK callbacks and OAuth GET routes. Static pages still load.
Health remains HTTP 200 for deployment probes, with `maintenance: true`.
Startup skips schema initialization, smoke fixtures and embedded draft processing.
The standalone draft worker refuses to start while this flag is set in its environment.
A configured read-only migration preflight may still run.

## Required before real transfer

- Securely configure the target connection and verify TLS, permissions, schema and session pooling.
- Confirm database region, privacy obligations and access permissions before moving real data.
- Schedule downtime and stop any separate workers, scripts and external database writers.
- Deploy maintenance mode, verify the live commit and health marker, confirm callbacks return 503,
  and verify all previous processes and in-flight requests have stopped. Environment changes do
  not retroactively stop old processes. A 503 is not a guarantee of upstream VK redelivery.
- Only then create a private, encrypted source backup and verify that it can be restored.
- Keep the source unchanged, restore to the empty prepared destination, verify all rows,
  constraints, permissions and encrypted records. Preserve the existing encryption and session
  secrets securely; never copy them into chat, source code, CI or logs.
- Update DATABASE_URL only while maintenance remains active. Before allowing traffic, verify
  connection and schema using a separately approved read-only check.
- Disable maintenance and confirm the intended deploy, login, CRM, worker and VK pilot.
  Do not enable public registration or payments as part of this migration.
- If verification fails before new writes, revert DATABASE_URL while maintenance is still active.
  If writes reached the destination, reconcile before switching back.

This flag is an application gate, not a database write lock, full backup or proof of quiescence.
Do not start a migration solely because the health endpoint reports maintenance.

## Post-restore comparison

While the source is still the active DATABASE_URL and both databases are
quiescent, set VELTRIX_MIGRATION_COMPARE=1 together with the existing target
preflight connection and maintenance mode. The comparison verifies schema,
constraints, target privacy, every field of all 21 tables, and session advisory
lock support. It reads in bounded batches and reports only a status; row data
must never be logged. The read-only target role must be able to see every
application row. Both snapshots must be stable for the result to be meaningful.
Expect rows_match; any other result blocks switching. Disable comparison and
clear the temporary target connection before reopening traffic. This is not
a backup or evidence that a migration has actually occurred.

## Target TLS certificate

The read-only migration probe now uses the public Supabase Root 2021 CA
downloaded by the project owner from Database Settings. The checked-in
certificate is public, not a credential. The probe retains verify-full
(hostname and certificate validation), and fails closed if the certificate is
missing. The current source connection is unchanged. Before switching production
DATABASE_URL, separately configure and test verified TLS for the active database.
Never bypass certificate validation or print the connection string.
