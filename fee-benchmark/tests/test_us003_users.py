"""CLI-US-003: Admin manages staff accounts and roles."""
import re
import smtplib
from datetime import timedelta

import pytest
from sqlalchemy import text

from conftest import PASSWORD, audit_rows, login, upload, user_row
from feebench import ops
from feebench.auth import COOKIE, MSG_BAD_CREDENTIALS, MSG_LINK_EXPIRED
from feebench.views.users import MSG_DUPLICATE, MSG_LAST_ADMIN


def _link_path(resp):
    m = re.search(rb'class="onetime-link">([^<]+)<', resp.data)
    assert m, resp.data
    return "/set-password/" + m.group(1).decode().rsplit("/set-password/", 1)[1]


def _uid(owner_engine, email):
    with owner_engine.connect() as conn:
        return conn.execute(text("SELECT id FROM users WHERE email_norm=:e"), {"e": email}).scalar()


@pytest.fixture
def no_email(monkeypatch):
    sent = []

    class Boom:
        def __init__(self, *a, **k):
            sent.append(a)
            raise AssertionError("the app must not send email")

    monkeypatch.setattr(smtplib, "SMTP", Boom)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Boom)
    return sent


def test_us003_ac1_invite_creates_invited_account_and_shows_24h_one_time_link_without_email(
        app, admin_client, owner_engine, no_email):
    r = admin_client.post("/admin/users", data={"email": "Rev.New@example.test", "display_name": "Rev New",
                                                "role": "reviewer"})
    assert r.status_code == 200
    path = _link_path(r)
    assert b"valid for 24 hours" in r.data and b"does not send email" in r.data
    uid = _uid(owner_engine, "rev.new@example.test")
    u = user_row(owner_engine, uid)
    assert u["status"] == "invited" and u["role"] == "reviewer" and u["password_hash"] is None
    with owner_engine.connect() as conn:
        link = conn.execute(text("SELECT created_at, expires_at FROM set_password_links WHERE user_id=:u"),
                            {"u": uid}).mappings().one()
    assert link["expires_at"] - link["created_at"] == timedelta(hours=24)
    assert no_email == []
    # The link works and activates the account.
    c = app.test_client()
    assert c.get(path).status_code == 200
    assert c.post(path, data={"password": "brand-new-pass-1", "confirm": "brand-new-pass-1"}).status_code == 302
    assert user_row(owner_engine, uid)["status"] == "active"
    assert login(c, "rev.new@example.test", "brand-new-pass-1").status_code == 302


def test_us003_ac2_used_or_expired_link_shows_expired_and_sets_no_password(app, admin_client, owner_engine, clock):
    used = _link_path(admin_client.post("/admin/users", data={"email": "a@example.test", "role": "reviewer"}))
    c = app.test_client()
    assert c.post(used, data={"password": "first-password-1", "confirm": "first-password-1"}).status_code == 302
    before = user_row(owner_engine, _uid(owner_engine, "a@example.test"))["password_hash"]
    for method in ("get", "post"):
        r = getattr(c, method)(used, data={"password": "second-password-1", "confirm": "second-password-1"})
        assert MSG_LINK_EXPIRED.encode() in r.data and b'name="password"' not in r.data
    assert user_row(owner_engine, _uid(owner_engine, "a@example.test"))["password_hash"] == before

    old = _link_path(admin_client.post("/admin/users", data={"email": "b@example.test", "role": "reviewer"}))
    clock.advance(hours=24, seconds=1)
    r = c.post(old, data={"password": "second-password-1", "confirm": "second-password-1"})
    assert MSG_LINK_EXPIRED.encode() in r.data
    assert user_row(owner_engine, _uid(owner_engine, "b@example.test"))["password_hash"] is None
    assert MSG_LINK_EXPIRED.encode() in c.get("/set-password/not-a-real-token").data


def test_us003_ac3_same_email_again_is_refused(admin_client, reviewer, owner_engine):
    n_before = len(audit_rows(owner_engine))
    r = admin_client.post("/admin/users", data={"email": reviewer["email"].upper(), "role": "admin"})
    assert r.status_code == 409 and MSG_DUPLICATE.encode() in r.data
    assert len(audit_rows(owner_engine)) == n_before


def test_us003_ac4_reviewer_cannot_change_a_role(reviewer_client, make_user, owner_engine):
    other = make_user("other@example.test", role="reviewer")
    r = reviewer_client.post(f"/admin/users/{other}/role", data={"role": "admin"})
    assert r.status_code == 403
    assert user_row(owner_engine, other)["role"] == "reviewer"
    r = reviewer_client.post(f"/admin/users/{other}/deactivate")
    assert r.status_code == 403 and user_row(owner_engine, other)["status"] == "active"


def test_us003_ac5_new_role_applies_on_next_request_without_signing_in_again(admin_client, reviewer_client, reviewer):
    assert reviewer_client.get("/admin/users").status_code == 403
    assert admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "admin"}).status_code == 302
    assert reviewer_client.get("/admin/users").status_code == 200
    assert admin_client.post(f"/admin/users/{reviewer['id']}/role", data={"role": "reviewer"}).status_code == 302
    assert reviewer_client.get("/admin/users").status_code == 403


def test_us003_ac6_deactivation_ends_open_session_refuses_sign_in_and_keeps_their_work(
        app, admin_client, reviewer_client, reviewer):
    assert upload(reviewer_client, "made-up-by-rita.pdf").status_code == 302
    assert admin_client.post(f"/admin/users/{reviewer['id']}/deactivate").status_code == 302
    # Next request (well within 1 minute) is signed out.
    r = reviewer_client.get("/library")
    assert r.status_code == 302 and "/sign-in" in r.headers["Location"]
    assert reviewer_client.get("/api/files").status_code == 401
    r = login(app.test_client(), reviewer["email"])
    assert r.status_code == 401 and MSG_BAD_CREDENTIALS.encode() in r.data
    files = admin_client.get("/api/files").get_json()["files"]
    assert [(f["name"], f["uploaded_by"]) for f in files] == [("made-up-by-rita.pdf", reviewer["email"])]
    page = admin_client.get("/admin/users").data
    assert reviewer["email"].encode() in page and b"Deactivated" in page


def test_us003_ac7_only_active_admin_cannot_deactivate_or_demote_herself(admin_client, admin, owner_engine, reviewer):
    n_before = len(audit_rows(owner_engine))
    r = admin_client.post(f"/admin/users/{admin['id']}/deactivate")
    assert r.status_code == 400 and MSG_LAST_ADMIN.encode() in r.data
    r = admin_client.post(f"/admin/users/{admin['id']}/role", data={"role": "reviewer"})
    assert r.status_code == 400 and MSG_LAST_ADMIN.encode() in r.data
    u = user_row(owner_engine, admin["id"])
    assert u["role"] == "admin" and u["status"] == "active"
    assert len(audit_rows(owner_engine)) == n_before
    assert admin_client.get("/admin/users").status_code == 200


def test_us003_ac8_new_link_cancels_older_link(app, admin_client, owner_engine):
    first = _link_path(admin_client.post("/admin/users", data={"email": "c@example.test", "role": "reviewer"}))
    uid = _uid(owner_engine, "c@example.test")
    second = _link_path(admin_client.post(f"/admin/users/{uid}/link"))
    third = _link_path(admin_client.post(f"/admin/users/{uid}/link"))
    c = app.test_client()
    for old in (first, second):
        r = c.post(old, data={"password": "some-password-12", "confirm": "some-password-12"})
        assert MSG_LINK_EXPIRED.encode() in r.data
    assert user_row(owner_engine, uid)["password_hash"] is None
    assert c.post(third, data={"password": "some-password-12", "confirm": "some-password-12"}).status_code == 302
    assert user_row(owner_engine, uid)["status"] == "active"


def test_us003_ac8_new_link_works_as_password_reset_for_active_user(app, admin_client, reviewer, reviewer_client):
    path = _link_path(admin_client.post(f"/admin/users/{reviewer['id']}/link"))
    c = app.test_client()
    assert c.post(path, data={"password": "reset-password-99", "confirm": "reset-password-99"}).status_code == 302
    assert login(c, reviewer["email"], PASSWORD).status_code == 401
    assert login(c, reviewer["email"], "reset-password-99").status_code == 302
    assert reviewer_client.get("/library").status_code == 302  # old session ended by the reset


def test_us003_ac9_first_setup_creates_exactly_one_active_admin_andrea(test_db, owner_engine, tmp_path, monkeypatch):
    from conftest import build_app, truncate_all

    truncate_all(owner_engine)
    owner = test_db[1]
    assert ops.seed_admin(owner, "andrea@example.test", "Andrea", "placeholder-setup-pw-1") is True
    assert ops.seed_admin(owner, "someone@example.test", "Someone", "placeholder-setup-pw-2") is False
    a = build_app(test_db[0], "test", tmp_path / "s9")
    c = a.test_client()
    assert login(c, "andrea@example.test", "placeholder-setup-pw-1").status_code == 302
    users = c.get("/api/users").get_json()["users"]
    assert users == [{"id": users[0]["id"], "email": "andrea@example.test", "name": "Andrea",
                      "role": "admin", "status": "active"}]
    page = c.get("/admin/users").data
    assert page.count(b"data-user-id=") == 1 and b"Admin" in page and b"Active" in page
    a.extensions["feebench_engine"].dispose()


def test_us003_ac9_seed_never_accepts_a_short_password(test_db, owner_engine):
    from conftest import truncate_all

    truncate_all(owner_engine)
    with pytest.raises(RuntimeError):
        ops.seed_admin(test_db[1], "andrea@example.test", "Andrea", "short")


def test_us003_ac10_domain_limit_off_by_default_accepts_any_domain(admin_client):
    page = admin_client.get("/admin/settings").data
    assert b'name="enabled" checked' not in page
    for email in ("x@anydomain.test", "y@gmail.example", "z@cli.example"):
        r = admin_client.post("/admin/users", data={"email": email, "role": "reviewer"})
        assert r.status_code == 200 and b"onetime-link" in r.data


def test_us003_ac11_domain_limit_on_refuses_other_domains(admin_client, owner_engine):
    assert admin_client.post("/admin/settings", data={"enabled": "on", "domain": "cli.example"}).status_code == 302
    r = admin_client.post("/admin/users", data={"email": "out@other.example", "role": "reviewer"})
    assert r.status_code == 400
    assert b"Invites are limited to the cli.example email domain" in r.data
    assert _uid(owner_engine, "out@other.example") is None
    r = admin_client.post("/admin/users", data={"email": "in@cli.example", "role": "reviewer"})
    assert r.status_code == 200 and b"onetime-link" in r.data
