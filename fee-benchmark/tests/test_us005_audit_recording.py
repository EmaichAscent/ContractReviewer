"""CLI-US-005: Audit log recording."""
import re
import time
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

from conftest import PASSWORD, _url_for_db, audit_rows, login, upload, user_row
from feebench.auth import COOKIE


def _link_path(resp):
    return "/set-password/" + re.search(rb'class="onetime-link">([^<]+)<', resp.data).group(1).decode().rsplit(
        "/set-password/", 1)[1]


def test_us005_ac1_every_release_0a_action_writes_one_entry_within_5_seconds(
        app, admin, reviewer, owner_engine, make_user):
    start = datetime.now(timezone.utc)
    a = app.test_client()
    expected = []  # (action, user_id, object_type, object_id)

    login(a, admin["email"]); expected.append(("auth.sign_in", admin["id"], "user", str(admin["id"])))
    r = a.post("/admin/users", data={"email": "new@example.test", "role": "reviewer"})
    new_id = user_row(owner_engine, reviewer["id"])["id"] + 1
    expected += [("user.invite", admin["id"], "user", str(new_id)), ("user.link_issued", admin["id"], "user", str(new_id))]
    a.post(_link_path(r), data={"password": "a-new-password-1", "confirm": "a-new-password-1"})
    expected.append(("user.password_set", new_id, "user", str(new_id)))
    a.post(f"/admin/users/{new_id}/link"); expected.append(("user.link_issued", admin["id"], "user", str(new_id)))
    a.post(f"/admin/users/{new_id}/role", data={"role": "admin"})
    expected.append(("user.role_change", admin["id"], "user", str(new_id)))
    a.post(f"/admin/users/{new_id}/deactivate"); expected.append(("user.deactivate", admin["id"], "user", str(new_id)))
    a.post(f"/admin/users/{new_id}/reactivate"); expected.append(("user.reactivate", admin["id"], "user", str(new_id)))
    a.post("/admin/settings", data={"enabled": "on", "domain": "example.test"})
    expected.append(("settings.change", admin["id"], "setting", "invite_domain_limit"))
    upload(a, "made-up-audit.pdf"); expected.append(("file.upload", admin["id"], "file", "1"))
    a.get("/files/1/download"); expected.append(("file.download", admin["id"], "file", "1"))
    a.post("/files/1/remove", data={"reason": "Made-up test removal"}); expected.append(("file.remove", admin["id"], "file", "1"))
    a.post("/sign-out"); expected.append(("auth.sign_out", admin["id"], "user", str(admin["id"])))

    r = app.test_client()
    for _ in range(5):
        login(r, reviewer["email"], "wrong-password-xyz")
        expected.append(("auth.sign_in_failed", reviewer["id"], "user", str(reviewer["id"])))
    expected.append(("auth.lockout", reviewer["id"], "user", str(reviewer["id"])))

    got = [(e["action"], e["user_id"], e["object_type"], e["object_id"]) for e in audit_rows(owner_engine)]
    # The lockout entry is written straight after the 5th failure.
    assert sorted(got) == sorted(expected)
    assert len(got) == len(expected)
    end = datetime.now(timezone.utc)
    for e in audit_rows(owner_engine):
        assert e["occurred_at"].tzinfo is not None              # stored as UTC timestamptz
        assert start - timedelta(seconds=1) <= e["occurred_at"] <= end + timedelta(seconds=1)
        assert e["action"] and e["object_type"] and e["object_id"]
    # Each entry is committed with the change itself, so it is readable at once (well within 5 s).
    t0 = time.monotonic()
    a2 = app.test_client(); login(a2, admin["email"])
    assert audit_rows(owner_engine)[-1]["action"] == "auth.sign_in" and time.monotonic() - t0 < 5
    # Shown in ET.
    page = a2.get(f"/admin/audit/{audit_rows(owner_engine)[-1]['id']}").data
    assert b" ET" in page


def test_us005_ac2_field_change_holds_old_and_new_value(admin_client, reviewer, owner_engine):
    admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "admin"})
    e = audit_rows(owner_engine, "user.role_change")[-1]
    assert e["old_values"] == {"role": "reviewer"} and e["new_values"] == {"role": "admin"}
    admin_client.post("/admin/settings", data={"enabled": "on", "domain": "cli.example"})
    s = audit_rows(owner_engine, "settings.change")[-1]
    assert s["old_values"] == {"enabled": False, "domain": ""}
    assert s["new_values"] == {"enabled": True, "domain": "cli.example"}


def test_us005_ac3_failed_validation_writes_no_change_entry(app, admin_client, admin, reviewer, owner_engine):
    before = len(audit_rows(owner_engine))
    admin_client.post("/admin/users", data={"email": reviewer["email"], "role": "reviewer"})   # duplicate
    admin_client.post("/admin/users", data={"email": "not-an-email", "role": "reviewer"})     # bad email
    admin_client.post("/admin/users", data={"email": "x@example.test", "role": "owner"})      # bad role
    admin_client.post(f"/admin/users/{admin['id']}/deactivate")                               # last admin
    admin_client.post("/admin/settings", data={"enabled": "on", "domain": "not a domain"})    # bad domain
    r = admin_client.post("/admin/users", data={"email": "y@example.test", "role": "reviewer"})
    path = _link_path(r)
    mid = len(audit_rows(owner_engine))
    assert mid == before + 2  # only the valid invite (invite + link issued)
    app.test_client().post(path, data={"password": "short", "confirm": "short"})             # too short
    assert len(audit_rows(owner_engine)) == mid
    # A failed sign-in still writes its own entry.
    login(app.test_client(), reviewer["email"], "wrong-password-xyz")
    assert [e["action"] for e in audit_rows(owner_engine)[mid:]] == ["auth.sign_in_failed"]


def test_us005_ac4_app_login_has_insert_and_read_only_on_the_log(test_db, owner_engine, admin_client):
    with owner_engine.connect() as conn:
        privs = {r[0] for r in conn.execute(text(
            """SELECT privilege_type FROM information_schema.role_table_grants
                WHERE table_name='audit_log' AND grantee='cli_fb_app'"""))}
    assert privs == {"INSERT", "SELECT"}
    app_eng = create_engine(_url_for_db(test_db[0], "cli_fb_app"))
    try:
        for sql in ("UPDATE audit_log SET action='x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
            with pytest.raises(DBAPIError, match="permission denied"):
                with app_eng.begin() as conn:
                    conn.execute(text(sql))
    finally:
        app_eng.dispose()
    # Even the owner cannot change entries (append-only trigger).
    with pytest.raises(DBAPIError, match="append-only"):
        with owner_engine.begin() as conn:
            conn.execute(text("UPDATE audit_log SET action='x'"))


def test_us005_ac5_if_the_log_entry_cannot_be_written_the_change_rolls_back(admin_client, reviewer, owner_engine):
    with owner_engine.begin() as conn:
        conn.execute(text("REVOKE INSERT ON audit_log FROM cli_fb_app"))
    try:
        r = admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "admin"})
        assert r.status_code == 500 and b"Could not save. Try again." in r.data
        assert user_row(owner_engine, reviewer["id"])["role"] == "reviewer"
        r = admin_client.post(f"/admin/users/{reviewer['id']}/deactivate")
        assert b"Could not save. Try again." in r.data
        assert user_row(owner_engine, reviewer["id"])["status"] == "active"
        r = upload(admin_client, "made-up-rollback.pdf")
        assert b"Could not save. Try again." in r.data
    finally:
        with owner_engine.begin() as conn:
            conn.execute(text("GRANT INSERT ON audit_log TO cli_fb_app"))
    files = admin_client.get("/api/files").get_json()["files"]
    assert files == []
    root = admin_client.application.extensions["feebench_storage"]
    assert list((root / "objects").iterdir()) == []  # no orphan bytes either


def test_us005_ac6_log_never_contains_passwords_hashes_links_tokens_or_document_text(
        app, admin, reviewer, owner_engine):
    a = app.test_client()
    login(a, admin["email"])
    session_token = a.get_cookie(COOKIE).value
    r = a.post("/admin/users", data={"email": "z@example.test", "role": "reviewer"})
    link = re.search(rb'class="onetime-link">([^<]+)<', r.data).group(1).decode()
    token = link.rsplit("/", 1)[1]
    a.post(f"/set-password/{token}", data={"password": "zz-secret-password-1", "confirm": "zz-secret-password-1"})
    doc_text = b"%PDF-1.4 MADE-UP CONFIDENTIAL FEE TEXT 12345"
    upload(a, "made-up-doc.pdf", doc_text)
    a.get("/files/1/download")
    login(app.test_client(), reviewer["email"], "typo-password-secret")
    login(app.test_client(), reviewer["email"], PASSWORD)
    with owner_engine.connect() as conn:
        dump = " ".join(str(v) for row in conn.execute(text("SELECT * FROM audit_log")) for v in row)
        hashes = [h for (h,) in conn.execute(text("SELECT password_hash FROM users WHERE password_hash IS NOT NULL"))]
    for needle in [PASSWORD, "zz-secret-password-1", "typo-password-secret", session_token, token, link,
                   doc_text.decode(), "CONFIDENTIAL FEE TEXT", "$argon2", *hashes]:
        assert needle not in dump, needle
