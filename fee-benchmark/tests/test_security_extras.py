"""Extra hardening checks (not tied to a single AC)."""
import re

from conftest import PASSWORD, build_app, login


def test_forms_are_rejected_without_csrf_token(test_db, owner_engine, tmp_path, make_user):
    from conftest import truncate_all

    truncate_all(owner_engine)
    make_user("andrea@example.test", role="admin")
    a = build_app(test_db[0], "test", tmp_path / "c", WTF_CSRF_ENABLED=True)
    c = a.test_client()
    assert c.post("/sign-in", data={"email": "andrea@example.test", "password": PASSWORD}).status_code == 400
    page = c.get("/sign-in").data
    token = re.search(rb'name="csrf_token" value="([^"]+)"', page).group(1).decode()
    r = c.post("/sign-in", data={"email": "andrea@example.test", "password": PASSWORD, "csrf_token": token})
    assert r.status_code == 302
    assert c.post("/admin/users", data={"email": "x@example.test", "role": "admin"}).status_code == 400
    a.extensions["feebench_engine"].dispose()


def test_sign_in_next_parameter_cannot_redirect_off_site(app, reviewer):
    c = app.test_client()
    for bad in ("https://evil.example/", "//evil.example/", "/\\evil.example"):
        r = c.post("/sign-in", data={"email": reviewer["email"], "password": PASSWORD, "next": bad})
        assert r.headers["Location"].endswith("/library"), bad
        c.post("/sign-out")


def test_security_headers_present(client):
    r = client.get("/sign-in")
    assert r.headers["X-Frame-Options"] == "DENY"
    assert r.headers["Referrer-Policy"] == "no-referrer"
    assert "default-src 'self'" in r.headers["Content-Security-Policy"]
