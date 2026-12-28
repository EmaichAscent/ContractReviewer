"""CLI-US-004: Role permissions enforced on every screen and request."""
import re

import pytest

from conftest import upload
from feebench import access

ADMIN_ONLY_GET = ["/admin/users", "/api/users", "/admin/audit", "/admin/fee-types", "/admin/suggestions",
                  "/admin/settings"]
MENU_ADMIN_ITEMS = ["users", "fee-types", "unit-bases", "fees", "suggestions", "audit", "settings"]


def test_us004_ac1_reviewer_gets_403_and_no_user_data_from_users_page_and_api(reviewer_client, admin):
    for path in ("/admin/users", "/api/users"):
        r = reviewer_client.get(path)
        assert r.status_code == 403, path
        assert admin["email"].encode() not in r.data
    r = reviewer_client.post("/admin/users", data={"email": "sneaky@example.test", "role": "admin"})
    assert r.status_code == 403


def test_us004_ac2_reviewer_gets_403_on_audit_fee_type_suggestion_and_remove_file(reviewer_client, admin_client):
    upload(admin_client, "made-up-remove.pdf")
    fid = admin_client.get("/api/files").get_json()["files"][0]["id"]
    for path in ("/admin/audit", "/admin/audit/1", "/admin/fee-types", "/admin/suggestions"):
        assert reviewer_client.get(path).status_code == 403, path
    assert reviewer_client.post(f"/files/{fid}/remove").status_code == 403
    assert len(admin_client.get("/api/files").get_json()["files"]) == 1  # not removed


def test_us004_ac3_admin_gets_200_on_the_same_addresses(admin_client):
    upload(admin_client, "made-up-remove.pdf")
    fid = admin_client.get("/api/files").get_json()["files"][0]["id"]
    for path in ("/admin/audit", "/admin/fee-types", "/admin/suggestions", "/admin/users", "/api/users"):
        assert admin_client.get(path).status_code == 200, path
    assert admin_client.post(f"/files/{fid}/remove", data={"reason": "Made-up test removal"}).status_code == 200
    assert admin_client.get("/api/files").get_json()["files"] == []


def _menu(html: bytes):
    return set(re.findall(rb'data-menu="([^"]+)"', html))


def test_us004_ac4_reviewer_menu_hides_admin_only_items(reviewer_client, admin_client):
    rev = _menu(reviewer_client.get("/library").data)
    adm = _menu(admin_client.get("/library").data)
    assert rev == {b"library"}
    assert adm == {b"library"} | {i.encode() for i in MENU_ADMIN_ITEMS}


def test_us004_ac5_signed_out_api_calls_get_401_and_only_sign_in_and_health_are_public(app):
    anon = app.test_client()
    table = access.role_table(app)
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/api/"):
            continue
        path = re.sub(r"<[^>]+>", "1", rule.rule)
        for method in rule.methods - {"HEAD", "OPTIONS"}:
            r = anon.open(path, method=method)
            assert r.status_code == 401, (method, path)
    public = sorted(rule.rule for rule in app.url_map.iter_rules() if table[rule.endpoint] == access.PUBLIC)
    # Sign-in, health check, plus the two the stories also require: the one-time
    # set-password link (CLI-US-003) and the stylesheet. Flagged to Product Bot.
    assert public == ["/healthz", "/set-password/<token>", "/sign-in", "/static/<path:filename>"]
    assert anon.get("/healthz").status_code == 200


def test_us004_ac6_every_route_declares_a_role(app):
    table = access.role_table(app)
    assert access.undeclared_routes(app) == []
    for rule in app.url_map.iter_rules():
        assert table[rule.endpoint] in access.ROLES, rule.rule


def test_us004_ac6_a_new_route_without_a_role_fails_the_check_and_is_refused(app, admin):
    from conftest import login

    @app.get("/admin/new-thing-without-role")
    def new_thing():  # pragma: no cover - must never run
        return "SHOULD NOT BE SERVED"

    assert access.undeclared_routes(app) == ["/admin/new-thing-without-role"]
    admin_client = app.test_client()
    login(admin_client, admin["email"])
    r = admin_client.get("/admin/new-thing-without-role")
    assert r.status_code == 403 and b"SHOULD NOT BE SERVED" not in r.data  # fail closed at runtime


def test_us004_ac6_app_refuses_to_start_with_an_undeclared_route(test_db, tmp_path):
    from flask import Blueprint

    from conftest import build_app

    bp = Blueprint("new_feature", __name__)

    @bp.get("/new-feature")
    def undeclared():  # pragma: no cover
        return "x"

    with pytest.raises(RuntimeError, match="without a declared role: /new-feature"):
        build_app(test_db[0], "test", tmp_path / "s", extra_blueprints=(bp,))
