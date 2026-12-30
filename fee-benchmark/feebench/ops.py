"""Setup and operations tasks run by Engineer (never by the web app).

Uses MIGRATION_DATABASE_URL: the database OWNER login. The web app itself uses
DATABASE_URL with the least-privilege cli_fb_app login. Nothing here prints
passwords, tokens or connection strings.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import shutil
import subprocess
import tarfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from sqlalchemy import create_engine, text

from . import audit
from .config import VALID_ENVS, normalize_db_url
from .security import hash_password, password_problem

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
APP_ROLE = "cli_fb_app"

# Re-applied after a restore (pg_restore runs with --no-privileges).
GRANTS_SQL = """
DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'cli_fb_app') THEN CREATE ROLE cli_fb_app NOLOGIN; END IF;
END $$;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO cli_fb_app;
GRANT SELECT ON instance_meta TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE ON users, user_sessions, set_password_links, app_settings, stored_files, clients TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON login_throttle TO cli_fb_app;
GRANT SELECT, INSERT ON audit_log, age_flag_runs TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE ON unit_bases, fee_groups, fee_types, fees, file_processing_events TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON fee_type_aliases, fee_tiers, file_pages, file_tables, file_sheets TO cli_fb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON near_duplicate_flags TO cli_fb_app;
GRANT SELECT, INSERT ON extract_existing_runs TO cli_fb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO cli_fb_app;
"""


def _engine(url: str):
    return create_engine(normalize_db_url(url), future=True)


def migrate(owner_url: str, app_env: str) -> list[str]:
    """Apply pending migrations and stamp the database with its environment."""
    if app_env not in VALID_ENVS:
        raise RuntimeError(f"APP_ENV must be one of {VALID_ENVS}")
    eng = _engine(owner_url)
    applied_now = []
    with eng.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(424242)"))
        conn.execute(text("""CREATE TABLE IF NOT EXISTS schema_migrations (
                               version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"""))
        conn.execute(text("REVOKE ALL ON schema_migrations FROM PUBLIC"))
        done = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations"))}
        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.stem in done:
                continue
            conn.exec_driver_sql(path.read_text())
            conn.execute(text("INSERT INTO schema_migrations (version) VALUES (:v)"), {"v": path.stem})
            applied_now.append(path.stem)
        tables = {r[0] for r in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname='public'"))}
        if "unit_bases" in tables and "fee_types" in tables:
            from .seedload import SeedLoader
            SeedLoader.seed_all(conn)
        row = conn.execute(text("SELECT environment FROM instance_meta WHERE id=1")).first()
        if row is None:
            conn.execute(text("INSERT INTO instance_meta (id, app_name, environment) VALUES (1, 'cli-fee-benchmark', :e)"),
                         {"e": app_env})
        elif row[0] != app_env:
            raise RuntimeError(f"This database is stamped '{row[0]}', not '{app_env}'. Refusing to migrate.")
    eng.dispose()
    return applied_now


def set_app_role_password(owner_url: str, password: str) -> None:
    """Give the cli_fb_app role a login password (read from APP_DB_PASSWORD)."""
    if len(password) < 24:
        raise RuntimeError("APP_DB_PASSWORD must be at least 24 characters")
    eng = _engine(owner_url)
    with eng.begin() as conn:
        quoted = conn.exec_driver_sql("SELECT quote_literal(%s)", (password,)).scalar()
        conn.exec_driver_sql(f"ALTER ROLE {APP_ROLE} LOGIN PASSWORD {quoted}")
    eng.dispose()


def seed_admin(owner_url: str, email: str, name: str, password: str) -> bool:
    """Create the first admin (Andrea) only if the users table is empty. Returns True if created."""
    problem = password_problem(password)
    if problem:
        raise RuntimeError("INITIAL_ADMIN_PASSWORD: " + problem)
    if "@" not in email:
        raise RuntimeError("INITIAL_ADMIN_EMAIL is not an email address")
    eng = _engine(owner_url)
    try:
        with eng.begin() as conn:
            conn.execute(text("LOCK TABLE users IN EXCLUSIVE MODE"))
            if conn.execute(text("SELECT count(*) FROM users")).scalar():
                return False
            now = datetime.now(timezone.utc)
            uid = conn.execute(text("""INSERT INTO users (email, email_norm, display_name, role, status, password_hash,
                                                          password_set_at, created_at, updated_at)
                                       VALUES (:e, :en, :n, 'admin', 'active', :p, :t, :t, :t) RETURNING id"""),
                               {"e": email.strip(), "en": email.strip().lower(), "n": name.strip(),
                                "p": hash_password(password), "t": now}).scalar()
            audit.record(conn, action="user.seed_admin", object_type="user", object_id=uid, actor=None,
                         actor_email="system:setup",
                         new={"email": email.strip(), "display_name": name.strip(), "role": "admin", "status": "active"})
            return True
    finally:
        eng.dispose()


def recalculate_age_flags(owner_url: str, as_of=None) -> int:
    """Run the monthly older-than-5-years refresh once.

    Schedule (not installed anywhere): 00:05 ET on the 1st. Andrea, Dec 15, 2026:
    monthly, not nightly. This function does not register a scheduler and does
    not change Railway or any environment variable.
    """
    from datetime import datetime, timezone

    from .records import AgeFlagJob

    moment = as_of or datetime.now(timezone.utc)
    eng = _engine(owner_url)
    try:
        with eng.begin() as conn:
            result = AgeFlagJob.run(conn, moment)
        return len(result["newly_flagged"])
    finally:
        eng.dispose()


# ---------------------------------------------------------------- backup / restore test (CLI-US-001 AC5)

def _pg_env(url: str) -> tuple[list[str], dict]:
    u = urlsplit(normalize_db_url(url).replace("postgresql+psycopg://", "postgresql://"))
    env = dict(os.environ)
    if u.password:
        env["PGPASSWORD"] = u.password
    args = ["-h", u.hostname or "localhost", "-p", str(u.port or 5432), "-U", u.username or "postgres",
            "-d", u.path.lstrip("/")]
    return args, env


# instance_meta.environment is rewritten to the restore target on purpose, so its
# row text will not match the backup. Its row count is still compared.
_HASH_EXCLUDED = frozenset({"instance_meta"})

# The only statement removed before a restore. PostgreSQL 17+ pg_dump emits it;
# PostgreSQL 16 rejects it. Nothing else is removed.
_TIMEOUT_SET = "SET transaction_timeout = 0;"


def _quoted_table(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _snapshot(url: str) -> dict:
    """Row count and an order-independent content hash for every public table."""
    eng = _engine(url)
    counts, hashes = {}, {}
    with eng.connect() as conn:
        tables = [row[0] for row in conn.execute(text(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"))]
        for table in tables:
            ident = _quoted_table(table)
            counts[table] = conn.execute(text(f"SELECT count(*) FROM {ident}")).scalar()
            hashes[table] = conn.execute(text(
                f"""SELECT coalesce(md5(string_agg(md5(row_to_json(t)::text), ''
                                 ORDER BY md5(row_to_json(t)::text))), md5(''))
                      FROM {ident} AS t""")).scalar()
    eng.dispose()
    return {"counts": counts, "hashes": hashes}


def backup(owner_url: str, storage_dir: str, out_dir: str) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    args, env = _pg_env(owner_url)
    subprocess.run(["pg_dump", "-Fc", "--no-owner", "--no-privileges", "-f", str(out / "db.dump"), *args],
                   check=True, env=env, capture_output=True)
    with tarfile.open(out / "files.tar.gz", "w:gz") as tar:
        tar.add(Path(storage_dir) / "objects", arcname="objects")
    snap = _snapshot(owner_url)
    eng = _engine(owner_url)
    with eng.connect() as conn:
        files = [dict(r._mapping) for r in conn.execute(text(
            "SELECT id, storage_key, sha256 FROM stored_files ORDER BY id"))]
    eng.dispose()
    manifest = {"taken_at": datetime.now(timezone.utc).isoformat(), "counts": snap["counts"],
                "hashes": snap["hashes"], "files": files}
    (out / "manifest.json").write_text(json.dumps(manifest, default=str, indent=2))
    return manifest


_EXACT_TIMEOUT_ERROR = 'unrecognized configuration parameter "transaction_timeout"'
_EXACT_IGNORED_SUMMARY = "pg_restore: warning: errors ignored on restore: 1"


def _is_exact_timeout_error(line: str) -> bool:
    """The parameter name must end at the closing quote, so a longer name does not match."""
    start = line.find(_EXACT_TIMEOUT_ERROR)
    if start < 0:
        return False
    end = start + len(_EXACT_TIMEOUT_ERROR)
    return end == len(line) or not (line[end].isalnum() or line[end] == "_")


def _is_timeout_echo(line: str) -> bool:
    """The caret and the echoed SET that PostgreSQL prints under that one error."""
    if line.replace(" ", "") == "^":
        return True
    if line == "Command was: SET transaction_timeout = 0;":
        return True
    if line.startswith("LINE ") and line.partition(": ")[2].rstrip(";") == "SET transaction_timeout = 0":
        return True
    return False


def restore_stderr_is_harmless(stderr: str) -> bool:
    """True only for the single error unrecognized configuration parameter "transaction_timeout"
    together with exactly `errors ignored on restore: 1`.

    Any other error, any other ignored-error count, and any other warning fails.
    A line that merely mentions transaction_timeout is not this error.
    """
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    summaries = [line for line in lines if "errors ignored on restore:" in line]
    if summaries != [_EXACT_IGNORED_SUMMARY]:
        return False
    errors = [line for line in lines if line.startswith("pg_restore: error:") or line.startswith("ERROR:")]
    if len(errors) != 1 or not _is_exact_timeout_error(errors[0]):
        return False
    for line in lines:
        if line == _EXACT_IGNORED_SUMMARY or line == errors[0] or _is_timeout_echo(line):
            continue
        return False
    return True


def strip_transaction_timeout(sql: str) -> str:
    """Drop only the exact statement `SET transaction_timeout = 0;`."""
    kept = []
    for line in sql.splitlines(keepends=True):
        if line.strip() == _TIMEOUT_SET:
            continue
        kept.append(line)
    return "".join(kept)


def archive_to_sql(dump_path: str) -> str:
    """Turn a custom-format dump into SQL without connecting to a database."""
    completed = subprocess.run(
        ["pg_restore", "--no-owner", "--no-privileges", "-f", "-", str(dump_path)],
        check=True, capture_output=True)
    return completed.stdout.decode()


def apply_dump_sql(owner_url: str, sql: str) -> None:
    """Load SQL and stop on the first error. Nothing in the script is ignored."""
    args, env = _pg_env(owner_url)
    completed = subprocess.run(
        ["psql", "-v", "ON_ERROR_STOP=1", "--no-psqlrc", *args],
        input=sql.encode(), env=env, capture_output=True)
    if completed.returncode != 0:
        raise subprocess.CalledProcessError(
            completed.returncode, completed.args, output=completed.stdout, stderr=completed.stderr)


def restore(target_owner_url: str, target_storage_dir: str, backup_dir: str, target_env: str) -> None:
    """Restore a backup into an EMPTY, separate restore-test database and folder."""
    src = Path(backup_dir)
    sql = strip_transaction_timeout(archive_to_sql(src / "db.dump"))
    apply_dump_sql(target_owner_url, sql)
    eng = _engine(target_owner_url)
    with eng.begin() as conn:
        conn.execute(text("UPDATE instance_meta SET environment=:e WHERE id=1"), {"e": target_env})
        conn.exec_driver_sql(GRANTS_SQL)
    eng.dispose()
    target = Path(target_storage_dir)
    objects = target / "objects"
    if objects.exists() and any(objects.iterdir()):
        raise RuntimeError("restore target storage is not empty")
    target.mkdir(parents=True, exist_ok=True)
    with tarfile.open(src / "files.tar.gz", "r:gz") as tar:
        tar.extractall(target, filter="data")
    (target / ".cli-fee-benchmark-env").write_text(target_env + "\n")


def verify_restore(target_owner_url: str, target_storage_dir: str, backup_dir: str, samples: int = 5) -> dict:
    """Compare every public table, plus checksums of stored file bytes.

    instance_meta is counted but not hashed: restore rewrites its environment on purpose.
    """
    manifest = json.loads((Path(backup_dir) / "manifest.json").read_text())
    snap = _snapshot(target_owner_url)
    backup_counts = manifest["counts"]
    backup_hashes = manifest.get("hashes") or {}
    same_tables = set(snap["counts"]) == set(backup_counts) == set(backup_hashes)
    hashed = sorted(set(backup_hashes) - _HASH_EXCLUDED)
    hashes_match = same_tables and all(snap["hashes"].get(table) == backup_hashes.get(table) for table in hashed)
    files = manifest["files"]
    picked = random.sample(files, min(samples, len(files)))
    sample_results = []
    for f in picked:
        p = Path(target_storage_dir) / "objects" / f["storage_key"]
        ok = p.exists() and hashlib.sha256(p.read_bytes()).hexdigest() == f["sha256"]
        sample_results.append({"id": f["id"], "ok": ok})
    return {"counts_match": same_tables and snap["counts"] == backup_counts,
            "hashes_match": hashes_match,
            "backup_counts": backup_counts, "restored_counts": snap["counts"],
            "backup_hashes": backup_hashes, "restored_hashes": snap["hashes"],
            "samples": sample_results,
            "all_samples_ok": bool(sample_results) and all(s["ok"] for s in sample_results)}
