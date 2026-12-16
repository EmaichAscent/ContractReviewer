"""BUG-038: a plain browser sign-in form must pass CSRF on HTTPS.

The test client does what Chrome does under Referrer-Policy: same-origin:
the POST carries the sign-in page as Referer, and no CSRF header.
"""
import re

from conftest import PASSWORD, build_app, truncate_all
from feebench.auth import MSG_BAD_CREDENTIALS

BASE = "https://cli.example.test"
REFERER = BASE + "/sign-in"


def _app(test_db, owner_engine, tmp_path, make_user, **overrides):
    truncate_all(owner_engine)
    make_user("andrea@example.test", role="admin", name="Andrea")
    return build_app(test_db[0], "test", tmp_path / "bug038", force_https=True,
                     WTF_CSRF_ENABLED=True, **overrides)


def _token(page: bytes) -> str:
    return re.search(rb'name="csrf_token" value="([^"]+)"', page).group(1).decode()


def _post(client, token, email, password, referer=REFERER):
    headers = {}
    if referer is not None:
        headers["Referer"] = referer
    return client.post("/sign-in", base_url=BASE, headers=headers,
                       data={"email": email, "password": password, "csrf_token": token})


def test_tc_038_1_plain_form_with_wrong_password_is_not_form_expired(test_db, owner_engine, tmp_path, make_user):
    app = _app(test_db, owner_engine, tmp_path, make_user)
    try:
        client = app.test_client()
        page = client.get("/sign-in", base_url=BASE)
        assert page.headers["Referrer-Policy"] == "same-origin"
        response = _post(client, _token(page.data), "andrea@example.test", "not-the-password")
        assert response.status_code == 401
        assert MSG_BAD_CREDENTIALS.encode() in response.data
        assert b"Form expired" not in response.data
    finally:
        app.extensions["feebench_engine"].dispose()


def test_tc_038_2_plain_form_with_the_right_password_opens_the_home_library(
        test_db, owner_engine, tmp_path, make_user):
    app = _app(test_db, owner_engine, tmp_path, make_user)
    try:
        client = app.test_client()
        page = client.get("/sign-in", base_url=BASE)
        response = _post(client, _token(page.data), "andrea@example.test", PASSWORD)
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/library")
        home = client.get("/", base_url=BASE)
        assert home.status_code == 302 and home.headers["Location"].endswith("/library")
        assert b"<h1>Library</h1>" in client.get("/library", base_url=BASE).data
    finally:
        app.extensions["feebench_engine"].dispose()


def test_tc_038_3_missing_or_wrong_token_and_a_cross_site_post_are_refused(
        test_db, owner_engine, tmp_path, make_user):
    app = _app(test_db, owner_engine, tmp_path, make_user)
    try:
        client = app.test_client()
        page = client.get("/sign-in", base_url=BASE)
        token = _token(page.data)
        missing = client.post("/sign-in", base_url=BASE, headers={"Referer": REFERER},
                              data={"email": "andrea@example.test", "password": PASSWORD})
        assert missing.status_code == 400 and b"Form expired" in missing.data
        forged = _post(client, "not-the-token", "andrea@example.test", PASSWORD)
        assert forged.status_code == 400 and b"Form expired" in forged.data
        cross_site = _post(client, token, "andrea@example.test", PASSWORD,
                           referer="https://evil.example/sign-in")
        assert cross_site.status_code == 400 and b"Form expired" in cross_site.data
        # HTTPS still requires a same-origin Referer. Omitting it is not accepted.
        no_referer = _post(client, token, "andrea@example.test", PASSWORD, referer=None)
        assert no_referer.status_code == 400 and b"Form expired" in no_referer.data
    finally:
        app.extensions["feebench_engine"].dispose()


def test_tc_038_4_a_token_from_a_lost_session_is_form_expired_until_reload(
        test_db, owner_engine, tmp_path, make_user):
    app = _app(test_db, owner_engine, tmp_path, make_user)
    try:
        assert app.config["WTF_CSRF_TIME_LIMIT"] is None
        first = app.test_client()
        token = _token(first.get("/sign-in", base_url=BASE).data)
        # A new cookie jar is a lost or rotated form session. The old token must not match.
        fresh_browser = app.test_client()
        refused = _post(fresh_browser, token, "andrea@example.test", "not-the-password")
        assert refused.status_code == 400 and b"Form expired" in refused.data
        reloaded = fresh_browser.get("/sign-in", base_url=BASE)
        again = _post(fresh_browser, _token(reloaded.data), "andrea@example.test", "not-the-password")
        assert again.status_code == 401
        assert MSG_BAD_CREDENTIALS.encode() in again.data
        assert b"Form expired" not in again.data
    finally:
        app.extensions["feebench_engine"].dispose()
