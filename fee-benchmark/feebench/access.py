"""Role table enforced on the server for every route (CLI-US-004).

Every view must declare who may call it with @access(PUBLIC|STAFF|ADMIN).
A route with no declared role is refused (fail closed) and the route-list test
(tests/test_us004_permissions.py) fails the build.
"""
from __future__ import annotations

from flask import Flask, jsonify, redirect, render_template, request, url_for

PUBLIC = "public"   # anyone (sign-in page, health check, one-time set-password link, static CSS)
STAFF = "staff"     # any signed-in CLI staff member (Admin or Reviewer)
ADMIN = "admin"     # Admin only
ROLES = (PUBLIC, STAFF, ADMIN)

# Endpoints that Flask itself adds.
BUILTIN_ROLES = {"static": PUBLIC}


def access(role: str):
    if role not in ROLES:
        raise ValueError(f"unknown role {role!r}")

    def deco(fn):
        fn._access_role = role
        return fn

    return deco


def role_table(app: Flask) -> dict[str, str | None]:
    table = {}
    for endpoint, fn in app.view_functions.items():
        table[endpoint] = BUILTIN_ROLES.get(endpoint) or getattr(fn, "_access_role", None)
    return table


def undeclared_routes(app: Flask) -> list[str]:
    table = role_table(app)
    return sorted(rule.rule for rule in app.url_map.iter_rules() if table.get(rule.endpoint) is None)


def wants_json() -> bool:
    return request.path.startswith("/api/")


def unauthenticated_response():
    from .auth import clear_cookie_on

    if wants_json():
        resp = jsonify(error="Sign in required")
        resp.status_code = 401
    elif request.path.startswith("/files/"):
        # A stored file's address: 401 and the sign-in page, never file bytes.
        resp = app_response(render_template("sign_in.html", next=request.path,
                                            error="Please sign in to continue."), 401)
    else:
        nxt = request.full_path if request.query_string else request.path
        resp = redirect(url_for("auth.sign_in", next=nxt))
    return clear_cookie_on(resp)


def forbidden_response():
    if wants_json():
        resp = jsonify(error="Forbidden")
        resp.status_code = 403
        return resp
    return app_response(render_template("forbidden.html"), 403)


def app_response(body, status):
    from flask import make_response

    resp = make_response(body)
    resp.status_code = status
    return resp


def install(app: Flask) -> None:
    @app.before_request
    def enforce_role():
        endpoint = request.endpoint
        if endpoint is None:
            return None  # no such route: Flask answers 404/405 with no data
        role = app.config["ROLE_TABLE"].get(endpoint)
        if role is None:
            role = role_table(app).get(endpoint)  # routes added after startup
        if role is None:
            return forbidden_response()  # fail closed
        if role == PUBLIC:
            return None
        from .auth import current_user

        user = current_user()
        if user is None:
            return unauthenticated_response()
        if role == ADMIN and user["role"] != "admin":
            return forbidden_response()
        return None
