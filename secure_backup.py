#!/usr/bin/env python3
"""Private Render PostgreSQL backup helper. No database writes or Git changes."""
import getpass
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from urllib.parse import urlsplit, unquote

TABLES = (
    "users", "workspaces", "limits", "subscriptions", "sandbox_orders",
    "sandbox_payments", "sandbox_confirmation", "subscription_audit",
    "vk_pilot_events", "vk_links", "vk_communities", "vk_inbox", "vk_drafts",
    "worker_health", "vk_flows", "sessions", "verified_emails", "email_codes",
    "oauth_identities", "yandex_flows", "recovery_codes",
)

def parse_source(value):
    u = urlsplit(value)
    if (u.scheme not in ("postgres", "postgresql") or not u.hostname
            or not u.hostname.endswith(".render.com") or not u.hostname.startswith("dpg-")
            or not u.username or not u.password or u.fragment
            or u.port not in (None, 5432) or not re.fullmatch(r"/[A-Za-z0-9_]+", u.path)):
        raise ValueError("Use the external Render PostgreSQL URL.")
    fields = (u.hostname, "5432", u.path[1:], unquote(u.username), unquote(u.password))
    if any("\n" in x or "\r" in x or "\x00" in x for x in fields):
        raise ValueError("Unsupported connection parameters.")
    return fields

def pgpass(fields):
    return ":".join(s.replace("\\", "\\\\").replace(":", "\\:") for s in fields) + "\n"

def main():
    os.umask(0o077)
    for tool in ("pg_dump", "pg_restore", "gpg"):
        if not shutil.which(tool):
            raise RuntimeError("Missing required utility: " + tool)
    version = subprocess.check_output(["pg_dump", "--version"], text=True)
    match = re.search(r"PostgreSQL\) (\d+)", version)
    if not match or int(match[1]) < 18:
        raise RuntimeError("PostgreSQL client version 18 or newer required.")
    if not os.isatty(0):
        raise RuntimeError("Run in a private interactive terminal.")
    source = parse_source(getpass.getpass("Paste External Database URL (hidden): ").strip())
    phrase = getpass.getpass("New backup encryption passphrase (hidden): ")
    if len(phrase) < 16 or "\n" in phrase or "\r" in phrase or phrase != getpass.getpass("Repeat backup passphrase: "):
        raise ValueError("Passphrases must match and contain at least 16 characters.")
    folder = Path.home() / "veltrix-private"
    folder.mkdir(mode=0o700, exist_ok=True)
    if folder.is_symlink() or folder.stat().st_uid != os.getuid():
        raise RuntimeError("Unsafe backup directory.")
    folder.chmod(0o700)
    repo = Path(__file__).resolve().parent
    if folder.resolve().is_relative_to(repo):
        raise RuntimeError("Backup must be outside the repository.")
    dest = folder / ("veltrix-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f") + ".dump.gpg")
    with tempfile.TemporaryDirectory(prefix="backup-", dir=folder) as temp:
        tmp = Path(temp)
        credentials = tmp / "pgpass"
        credentials.write_text(pgpass(source), encoding="utf-8")
        credentials.chmod(0o600)
        raw = tmp / "backup.dump"
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(PGPASSFILE=str(credentials), PGSSLMODE="verify-full",
                   PGSSLROOTCERT="system", PGCONNECT_TIMEOUT="15")
        host, port, db, user, _ = source
        try:
            subprocess.run(["pg_dump", "-w", "-Fc", "-h", host, "-p", port,
                            "-U", user, "-d", db, "-t", "public.veltrix_*",
                            "-f", str(raw)], env=env, check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
        finally:
            credentials.unlink(missing_ok=True)
        listing = subprocess.check_output(["pg_restore", "--list", str(raw)], text=True,
                                          stderr=subprocess.DEVNULL, timeout=60)
        found = set(re.findall(r"TABLE DATA public veltrix_(\w+) ", listing))
        if found != set(TABLES):
            raise RuntimeError("Archive table inventory does not match expected 21 tables.")
        encrypted = tmp / "backup.dump.gpg"
        secret = (phrase + "\n").encode()
        gpg = ["gpg", "--no-options", "--batch", "--pinentry-mode", "loopback",
               "--no-symkey-cache", "--passphrase-fd", "0"]
        subprocess.run(gpg + ["--symmetric", "--cipher-algo", "AES256",
                             "--output", str(encrypted), str(raw)],
                       input=secret, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=300)
        # Verify the full decrypted archive, without printing its contents.
        check = tmp / "verified.dump"
        subprocess.run(gpg + ["--output", str(check), "--decrypt", str(encrypted)],
                       input=secret, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=300)
        def digest(path):
            with path.open("rb") as stream:
                return hashlib.file_digest(stream, "sha256").digest()
        if digest(raw) != digest(check):
            raise RuntimeError("Encrypted archive verification failed.")
        encrypted.replace(dest)
        dest.chmod(0o600)
    print("BACKUP OK: encrypted archive verified; 21 tables.")
    print("Private file:", dest)
    print("This is a preliminary backup, not a cutover snapshot or a tested restore.")
    print("Keep a separate encrypted copy and the passphrase in a safe place before migration.")

if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError) as error:
        # Only fixed messages above; never include connection strings.
        print("BACKUP FAILED: configuration or verification failed.")
        raise SystemExit(1) from None
    except (Exception, KeyboardInterrupt):
        print("BACKUP FAILED: operation interrupted or database/utility error.")
        raise SystemExit(1) from None
