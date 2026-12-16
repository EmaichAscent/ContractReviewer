"""CLI-US-001: Separate environments and own data store."""
import io
import subprocess

import pytest
from sqlalchemy import create_engine, text

from conftest import ADMIN_URL, build_app, create_database, drop_database, login, make_user_in, upload
from feebench import ops
from feebench.envguard import EnvironmentMismatch
from feebench.storage import StorageEnvMismatch


@pytest.fixture(scope="module")
def two_envs():
    staging = create_database("cli_fb_test_staging", "staging")
    production = create_database("cli_fb_test_production", "production")
    yield {"staging": staging, "production": production}
    drop_database("cli_fb_test_staging")
    drop_database("cli_fb_test_production")


def _signed_in(app, owner_url, email):
    make_user_in(owner_url, email, role="reviewer")
    c = app.test_client()
    assert login(c, email).status_code == 302
    return c


def test_us001_ac1_upload_in_staging_never_appears_in_production_and_reverse(two_envs, tmp_path):
    stg = build_app("cli_fb_test_staging", "staging", tmp_path / "stg")
    prd = build_app("cli_fb_test_production", "production", tmp_path / "prd")
    cs = _signed_in(stg, two_envs["staging"], "rev-stg@example.test")
    cp = _signed_in(prd, two_envs["production"], "rev-prd@example.test")

    assert upload(cs, "staging-only-test.pdf", b"%PDF staging bytes").status_code == 302
    assert upload(cp, "production-only-test.pdf", b"%PDF production bytes").status_code == 302

    s_names = [f["name"] for f in cs.get("/api/files").get_json()["files"]]
    p_names = [f["name"] for f in cp.get("/api/files").get_json()["files"]]
    assert s_names == ["staging-only-test.pdf"]
    assert p_names == ["production-only-test.pdf"]
    assert b"production-only-test.pdf" not in cs.get("/library").data
    assert b"staging-only-test.pdf" not in cp.get("/library").data
    # Bytes live in separate folders too.
    s_bytes = b"".join(p.read_bytes() for p in (tmp_path / "stg" / "objects").iterdir())
    p_bytes = b"".join(p.read_bytes() for p in (tmp_path / "prd" / "objects").iterdir())
    assert b"production bytes" not in s_bytes and b"staging bytes" not in p_bytes
    for a in (stg, prd):
        a.extensions["feebench_engine"].dispose()


def test_us001_ac1_app_refuses_to_start_against_another_environments_database_or_storage(two_envs, tmp_path):
    # Staging configuration pointed at the production database: refuses to start.
    with pytest.raises(EnvironmentMismatch):
        build_app("cli_fb_test_production", "staging", tmp_path / "x")
    # Staging database with a folder stamped for production: refuses to start.
    prd = build_app("cli_fb_test_production", "production", tmp_path / "prd2")
    prd.extensions["feebench_engine"].dispose()
    with pytest.raises(StorageEnvMismatch):
        build_app("cli_fb_test_staging", "staging", tmp_path / "prd2")


def test_us001_ac2_only_this_apps_logins_hold_rights_on_its_database(test_db, owner_engine, tmp_path, app):
    """Local half of AC2: inside the database, only the owner (migrations) and
    cli_fb_app hold any table rights, and the storage folder is owner-only.
    The production half is Engineer's written list (docs/ENVIRONMENTS.md)."""
    with owner_engine.connect() as conn:
        owner = conn.execute(text("SELECT current_user")).scalar()
        grantees = {r[0] for r in conn.execute(text(
            "SELECT DISTINCT grantee FROM information_schema.role_table_grants WHERE table_schema='public'"))}
        public_rights = conn.execute(text(
            "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema='public' AND grantee='PUBLIC'"
        )).scalar()
    assert grantees <= {owner, "cli_fb_app"}
    assert public_rights == 0
    root = app.extensions["feebench_storage"]
    assert oct(root.stat().st_mode & 0o777) == "0o700"


def test_us001_ac3_http_is_redirected_to_https_with_no_page_content(test_db, owner_engine, tmp_path, make_user):
    from conftest import truncate_all

    truncate_all(owner_engine)
    make_user("andrea@example.test", role="admin")
    a = build_app(test_db[0], "test", tmp_path / "s", force_https=True)
    c = a.test_client()
    for path in ["/sign-in", "/library", "/admin/users", "/api/files", "/files/1/download", "/set-password/abc"]:
        r = c.get(path, base_url="http://cli.example.test")
        assert r.status_code == 301, path
        assert r.headers["Location"] == "https://cli.example.test" + path
        assert r.data == b""
    # Behind Railway's proxy the original scheme arrives in X-Forwarded-Proto.
    r = c.get("/library", base_url="http://cli.example.test", headers={"X-Forwarded-Proto": "http"})
    assert r.status_code == 301 and r.data == b""
    r = c.get("/sign-in", base_url="https://cli.example.test")
    assert r.status_code == 200
    assert "max-age=31536000" in r.headers["Strict-Transport-Security"]
    r = c.get("/sign-in", base_url="http://cli.example.test", headers={"X-Forwarded-Proto": "https"})
    assert r.status_code == 200
    a.extensions["feebench_engine"].dispose()


def test_us001_ac4_stored_file_is_never_served_to_someone_not_signed_in(app, reviewer_client):
    secret_bytes = b"%PDF-1.4 MADE-UP-CONFIDENTIAL-BYTES"
    assert upload(reviewer_client, "made-up.pdf", secret_bytes).status_code == 302
    fid = reviewer_client.get("/api/files").get_json()["files"][0]["id"]
    key = next((app.extensions["feebench_storage"] / "objects").iterdir()).name
    anon = app.test_client()
    r = anon.get(f"/files/{fid}/download")
    assert r.status_code in (401, 403)
    assert secret_bytes not in r.data
    r = anon.get("/api/files")
    assert r.status_code == 401 and b"made-up.pdf" not in r.data
    # The raw storage folder is not web-served under any guessable address.
    for p in [f"/objects/{key}", f"/storage/{key}", f"/static/../storage/objects/{key}", f"/{key}"]:
        r = anon.get(p)
        assert r.status_code in (401, 403, 404) and secret_bytes not in r.data
    # Signed in, the same file downloads.
    assert reviewer_client.get(f"/files/{fid}/download").data == secret_bytes


def test_restore_ignores_only_a_newer_clients_transaction_timeout_setting():
    harmless = """pg_restore: error: could not execute query: ERROR:  unrecognized configuration parameter "transaction_timeout"
Command was: SET transaction_timeout = 0;
pg_restore: warning: errors ignored on restore: 1
"""
    assert ops.restore_stderr_is_harmless(harmless)
    assert not ops.restore_stderr_is_harmless("")
    # A different error that only happens to mention transaction_timeout.
    lookalike = """pg_restore: error: could not execute query: ERROR:  duplicate key value violates unique constraint "stored_files_transaction_timeout"
pg_restore: warning: errors ignored on restore: 1
"""
    assert not ops.restore_stderr_is_harmless(lookalike)
    # The real error plus any second error.
    second = harmless + 'pg_restore: error: could not execute query: ERROR:  relation "clients" already exists\n'
    assert not ops.restore_stderr_is_harmless(second)
    # The real error with any ignored-error count other than 1.
    counted_as_two = harmless.replace("errors ignored on restore: 1", "errors ignored on restore: 2")
    assert not ops.restore_stderr_is_harmless(counted_as_two)
    # A longer parameter name is not the one statement we know.
    longer = harmless.replace(
        'parameter "transaction_timeout"',
        'parameter "transaction_timeout_extra"')
    assert not ops.restore_stderr_is_harmless(longer)
    # An extra warning is not ignored.
    assert not ops.restore_stderr_is_harmless(harmless + "pg_restore: warning: skipped something else\n")
    kept = ops.strip_transaction_timeout(
        "SET transaction_timeout = 0;\nCREATE TABLE kept (id int);\n-- transaction_timeout stays in a comment\n")
    assert "SET transaction_timeout = 0;" not in kept
    assert "CREATE TABLE kept" in kept
    assert "transaction_timeout stays" in kept
    assert ops.strip_transaction_timeout("SET transaction_timeout = 5;\n") == "SET transaction_timeout = 5;\n"


def test_restore_fails_when_a_real_dump_contains_an_unrelated_error(tmp_path):
    source = create_database("cli_fb_test_bad_restore_src", "test")
    storage = tmp_path / "storage"
    (storage / "objects").mkdir(parents=True)
    target = None
    try:
        ops.backup(source, str(storage), str(tmp_path / "backup"))
        sql = "SELECT made_up_missing_relation_zzz;\n" + ops.strip_transaction_timeout(
            ops.archive_to_sql(tmp_path / "backup" / "db.dump"))
        target = create_empty("cli_fb_test_bad_restore_dst")
        with pytest.raises(subprocess.CalledProcessError) as caught:
            ops.apply_dump_sql(target, sql)
        assert b"made_up_missing_relation_zzz" in caught.value.stderr
        eng = create_engine(target, future=True)
        try:
            with pytest.raises(Exception):
                with eng.connect() as conn:
                    conn.execute(text("SELECT count(*) FROM clients"))
        finally:
            eng.dispose()
    finally:
        drop_database("cli_fb_test_bad_restore_src")
        if target:
            drop_database("cli_fb_test_bad_restore_dst")


def test_us001_ac5_backup_restores_into_a_separate_database_with_matching_counts_and_files(tmp_path):
    prod_url = create_database("cli_fb_test_production_b", "production")
    prd = build_app("cli_fb_test_production_b", "production", tmp_path / "prd5")
    c = _signed_in(prd, prod_url, "rev-backup@example.test")
    for i in range(6):
        assert upload(c, f"made-up-{i}.pdf", f"%PDF made-up file {i}".encode()).status_code == 302
    prd.extensions["feebench_engine"].dispose()

    manifest = ops.backup(prod_url, str(tmp_path / "prd5"), str(tmp_path / "backup"))
    restore_url = create_empty("cli_fb_test_restore")
    try:
        ops.restore(restore_url, str(tmp_path / "restore-files"), str(tmp_path / "backup"), "restore-test")
        result = ops.verify_restore(restore_url, str(tmp_path / "restore-files"), str(tmp_path / "backup"), samples=5)
        assert result["counts_match"], result
        assert result["hashes_match"], result
        for table in ("users", "stored_files", "audit_log", "app_settings", "clients", "age_flag_runs"):
            assert table in result["restored_counts"], result["restored_counts"]
            assert table in result["restored_hashes"]
        assert result["restored_counts"]["stored_files"] == manifest["counts"]["stored_files"] >= 6
        assert len(result["samples"]) == 5 and result["all_samples_ok"]
        # The restored copy runs as its own environment, not as production.
        r = build_app("cli_fb_test_restore", "restore-test", tmp_path / "restore-files")
        r.extensions["feebench_engine"].dispose()
    finally:
        drop_database("cli_fb_test_restore")
        drop_database("cli_fb_test_production_b")


def create_empty(name):
    eng = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with eng.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    eng.dispose()
    from conftest import _url_for_db

    return _url_for_db(name)
