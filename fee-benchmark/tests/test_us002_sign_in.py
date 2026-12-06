"""CLI-US-002: Staff sign-in and sign-out."""
import re

from conftest import PASSWORD, audit_rows, login, upload
from feebench.auth import COOKIE, MSG_BAD_CREDENTIALS, MSG_LOCKED

LIB_MARKER = b"<h1>Library</h1>"


def test_us002_ac1_correct_email_and_password_opens_library_and_starts_session(app, reviewer, owner_engine):
    c = app.test_client()
    r = login(c, reviewer["email"])
    assert r.status_code == 302 and r.headers["Location"].endswith("/library")
    cookie = c.get_cookie(COOKIE)
    assert cookie is not None and cookie.http_only
    r = c.get("/library")
    assert r.status_code == 200 and LIB_MARKER in r.data
    with owner_engine.connect() as conn:
        from sqlalchemy import text
        assert conn.execute(text("SELECT count(*) FROM user_sessions WHERE revoked_at IS NULL")).scalar() == 1


def _body_without_csrf(r):
    return re.sub(rb'name="csrf_token" value="[^"]*"', b"", r.data)


def test_us002_ac2_wrong_password_and_unknown_email_get_identical_message(app, reviewer):
    c = app.test_client()
    wrong_pw = login(c, reviewer["email"], "wrong-password-123")
    unknown = login(c, "nobody@example.test", "wrong-password-123")
    wrong_email_case = login(c, "nobody@example.test", PASSWORD)
    for r in (wrong_pw, unknown, wrong_email_case):
        assert r.status_code == 401
        assert MSG_BAD_CREDENTIALS.encode() in r.data
        assert c.get_cookie(COOKIE) is None
    # Pages differ only in the echoed email field.
    a = _body_without_csrf(wrong_pw).replace(reviewer["email"].encode(), b"X")
    b = _body_without_csrf(unknown).replace(b"nobody@example.test", b"X")
    assert a == b


def test_us002_ac3_sixth_attempt_after_five_wrong_passwords_is_locked_even_with_right_password(
        app, reviewer, owner_engine, clock):
    c = app.test_client()
    for _ in range(5):
        clock.advance(minutes=2)  # all five within 15 minutes
        assert MSG_BAD_CREDENTIALS.encode() in login(c, reviewer["email"], "wrong-password-xyz").data
    r = login(c, reviewer["email"], PASSWORD)
    assert r.status_code == 401 and MSG_LOCKED.encode() in r.data
    assert c.get_cookie(COOKIE) is None
    lock = audit_rows(owner_engine, "auth.lockout")
    assert len(lock) == 1 and lock[0]["user_id"] == reviewer["id"]
    assert audit_rows(owner_engine, "auth.sign_in_locked")
    # After 15 minutes the right password works again.
    clock.advance(minutes=16)
    assert login(c, reviewer["email"], PASSWORD).status_code == 302


def test_us002_ac3_unknown_email_locks_the_same_way(app):
    c = app.test_client()
    for _ in range(5):
        login(c, "ghost@example.test", "wrong-password-xyz")
    assert MSG_LOCKED.encode() in login(c, "ghost@example.test", "anything-at-all").data


def test_us002_ac4_sixty_idle_minutes_sends_user_to_sign_in_with_no_data(app, reviewer_client, clock):
    upload(reviewer_client, "made-up-idle.pdf")
    clock.advance(minutes=59)
    assert reviewer_client.get("/library").status_code == 200  # activity resets the timer
    clock.advance(minutes=61)
    r = reviewer_client.get("/library")
    assert r.status_code == 302 and "/sign-in" in r.headers["Location"]
    assert b"made-up-idle.pdf" not in r.data
    r = reviewer_client.get("/library", follow_redirects=True)
    assert b"Sign in" in r.data and b"made-up-idle.pdf" not in r.data and LIB_MARKER not in r.data
    assert reviewer_client.get("/api/files").status_code == 401


def test_us002_ac5_after_sign_out_back_button_shows_no_library_data(app, reviewer_client):
    upload(reviewer_client, "made-up-back.pdf")
    lib = reviewer_client.get("/library")
    # The browser may not keep a copy of the page, so Back must re-request it.
    assert "no-store" in lib.headers["Cache-Control"]
    r = reviewer_client.post("/sign-out")
    assert r.status_code == 302 and "/sign-in" in r.headers["Location"]
    back = reviewer_client.get("/library", follow_redirects=True)
    assert b"Sign in" in back.data and b"made-up-back.pdf" not in back.data


def test_us002_ac6_not_signed_in_library_file_and_api_addresses_show_sign_in_and_no_data(app, reviewer_client):
    upload(reviewer_client, "made-up-anon.pdf", b"%PDF ANON-SECRET")
    anon = app.test_client()
    r = anon.get("/library")
    assert r.status_code == 302 and "/sign-in?next=/library" in r.headers["Location"]
    for path in ["/", "/library", "/admin/users", "/admin/audit"]:
        r = anon.get(path, follow_redirects=True)
        assert b"Sign in" in r.data and b"made-up-anon.pdf" not in r.data
    r = anon.get("/files/1/download")
    assert r.status_code == 401 and b"Sign in" in r.data and b"ANON-SECRET" not in r.data
    r = anon.get("/api/files")
    assert r.status_code == 401 and b"made-up-anon" not in r.data


def test_us002_ac7_no_create_account_link_and_sign_up_addresses_return_404(app):
    c = app.test_client()
    page = c.get("/sign-in").data.lower()
    for word in (b"create account", b"sign up", b"sign-up", b"signup", b"register"):
        assert word not in page
    for path in ["/sign-up", "/signup", "/register", "/api/sign-up", "/api/users/register"]:
        assert c.get(path).status_code == 404, path
        assert c.post(path, data={"email": "x@example.test"}).status_code in (404, 405), path


def test_us002_ac8_deactivated_account_with_correct_password_gets_same_message(app, make_user):
    make_user("gone@example.test", status="deactivated")
    r = login(app.test_client(), "gone@example.test", PASSWORD)
    assert r.status_code == 401 and MSG_BAD_CREDENTIALS.encode() in r.data


def test_us002_passwords_stored_only_as_salted_hash(app, owner_engine, admin_client):
    from conftest import user_row
    r = admin_client.post("/admin/users", data={"email": "new@example.test", "role": "reviewer"})
    link = re.search(rb'class="onetime-link">([^<]+)<', r.data).group(1).decode()
    path = link.split("localhost", 1)[1]
    c = app.test_client()
    assert c.post(path, data={"password": "short", "confirm": "short"}).status_code == 400
    assert c.post(path, data={"password": "long-enough-pw-1", "confirm": "long-enough-pw-1"}).status_code == 302
    with owner_engine.connect() as conn:
        from sqlalchemy import text
        h = conn.execute(text("SELECT password_hash FROM users WHERE email_norm='new@example.test'")).scalar()
    assert h.startswith("$argon2id$") and "long-enough-pw-1" not in h
