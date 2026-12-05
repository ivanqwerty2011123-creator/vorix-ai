"""Explicit database selection. Never copies or deletes application data."""
from migration_copy import validate_project
from migration_preflight import SUPABASE_CA

def select_database(env):
    source = env.get("DATABASE_URL", "").strip()
    backend = env.get("VELTRIX_DATABASE_BACKEND", "render").strip()
    if backend == "render":
        return source, {}
    if backend != "supabase":
        raise RuntimeError("Unknown Veltrix database backend")
    if env.get("VELTRIX_MIGRATION_CUTOVER_VERIFIED") != "1":
        raise RuntimeError("Veltrix cutover verification required")
    if env.get("VELTRIX_MIGRATION_COPY") == "1":
        raise RuntimeError("Disable migration copy before cutover")
    target = env.get("VELTRIX_TARGET_DATABASE_URL", "").strip()
    try:
        if not source:
            raise ValueError("Missing source")
        validate_project(source, target)
    except Exception:
        raise RuntimeError("Veltrix target configuration invalid") from None
    return target, {"sslmode": "verify-full", "sslrootcert": SUPABASE_CA}
