"""Opt-in server-side staging copy. Never switches the active database.
No data or credentials are logged. Source is never modified.
"""
import os
from urllib.parse import urlsplit
from migration_preflight import (
    TABLES, COLUMNS, CONSTRAINTS, PRIVATE, SUPABASE_CA, validate_target, compare_rows,
)

PROJECT_REF = "aacluhobyrelcrnvostp"
MIGRATION_LOCK = 748123092
WORKER_LOCK = 748123089

class MigrationBlocked(Exception):
    pass

def require(condition, code):
    if not condition:
        raise MigrationBlocked(code)

def validate_project(source, target):
    validate_target(target, source)
    u = urlsplit(target)
    require(
        u.hostname == "db." + PROJECT_REF + ".supabase.co"
        or (u.hostname.endswith(".pooler.supabase.com")
            and u.username == "postgres." + PROJECT_REF),
        "unexpected_project",
    )

def qualified(table):
    from psycopg import sql
    return sql.Identifier("public", table)

def copy_locked(src, dst):
    """Owns both transactions. Caller must supply fresh, non-autocommit connections."""
    from psycopg import sql
    with src.transaction(), dst.transaction():
        for conn in (src, dst):
            conn.execute("SET LOCAL lock_timeout = '5s'")
            conn.execute("SET LOCAL statement_timeout = '30s'")
        # Application writer uses this same advisory lock. Hold it until the
        # staging transaction ends, and refuse rather than wait for a live worker.
        require(src.execute("SELECT pg_try_advisory_xact_lock(%s)", (WORKER_LOCK,)).fetchone()[0],
                "source_worker_active")
        require(dst.execute("SELECT pg_try_advisory_xact_lock(%s)", (MIGRATION_LOCK,)).fetchone()[0],
                "migration_busy")
        names = sql.SQL(", ").join(qualified(t) for t in sorted(TABLES))
        src.execute(sql.SQL("LOCK TABLE {} IN SHARE MODE NOWAIT").format(names))
        dst.execute(sql.SQL("LOCK TABLE {} IN ACCESS EXCLUSIVE MODE NOWAIT").format(names))
        source_cols = src.execute(COLUMNS).fetchall()
        require(set(r[0] for r in source_cols) == set(TABLES)
                and source_cols == dst.execute(COLUMNS).fetchall(), "schema_mismatch")
        require(src.execute(CONSTRAINTS).fetchall() == dst.execute(CONSTRAINTS).fetchall(),
                "constraint_mismatch")
        require(tuple(dst.execute(PRIVATE).fetchone()) == (len(TABLES), len(TABLES), 0),
                "permissions_mismatch")
        for table in TABLES:
            if dst.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(qualified(table))).fetchone():
                # No overwrite, delete, or automatic recopy.
                require(compare_rows(src, dst) == "rows_match", "target_not_empty_or_changed")
                return "already_matches"
        # Current schema's foreign-key dependencies are ordered in TABLES.
        # PostgreSQL enforces constraints; unexpected dependencies roll back.
        for table in TABLES:
            cols = [r[1] for r in source_cols if r[0] == table]
            identifiers = sql.SQL(", ").join(sql.Identifier(c) for c in cols)
            read = sql.SQL("SELECT {} FROM {}").format(identifiers, qualified(table))
            write = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
                qualified(table), identifiers,
                sql.SQL(", ").join(sql.Placeholder() for _ in cols))
            with src.cursor(name="veltrix_copy_source") as reader, dst.cursor() as writer:
                reader.execute(read)
                while True:
                    batch = reader.fetchmany(100)
                    if not batch:
                        break
                    writer.executemany(write, batch)
        require(compare_rows(src, dst) == "rows_match", "row_mismatch")
        return "copied_and_verified"

def configured_copy():
    """Only callable in an explicitly authorized maintenance window.
    An independently retained and restore-tested backup is mandatory.
    No automatic cutover: source and target must remain frozen until verification.
    """
    if os.getenv("VELTRIX_MIGRATION_COPY") != "1":
        return "disabled"
    if os.getenv("VELTRIX_MAINTENANCE_MODE") != "1":
        return "maintenance_required"
    if os.getenv("VELTRIX_MIGRATION_BACKUP_VERIFIED") != "1":
        return "verified_backup_required"
    if os.getenv("VELTRIX_MIGRATION_WRITERS_DRAINED") != "1":
        return "drained_writers_required"
    source = os.getenv("DATABASE_URL", "").strip()
    target = os.getenv("VELTRIX_TARGET_DATABASE_URL", "").strip()
    try:
        require(bool(source), "source_missing")
        validate_project(source, target)
        import psycopg
        with psycopg.connect(source, connect_timeout=8) as src, psycopg.connect(
            target, connect_timeout=8, sslmode="verify-full", sslrootcert=SUPABASE_CA
        ) as dst:
            return copy_locked(src, dst)
    except MigrationBlocked as exc:
        # All messages above are fixed codes, never database contents.
        return str(exc)
    except Exception:
        return "copy_failed_no_details"
