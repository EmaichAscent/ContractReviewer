"""Users page (admin only): invite, change role, deactivate/reactivate, issue a one-time link (CLI-US-003)."""
from __future__ import annotations

import json
import re

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from .. import audit, auth
from ..access import ADMIN, access
from ..db import all_rows, one, run, scalar, tx
from ..timeutil import now

bp = Blueprint("users", __name__)

ROLES = ("admin", "reviewer")
MSG_DUPLICATE = "An account with this email already exists"
MSG_LAST_ADMIN = "At least one active admin is required"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DOMAIN_KEY = "invite_domain_limit"
DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+$")


class Refused(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message, self.status = message, status


def _users(conn):
    return all_rows(conn, """SELECT id, email, display_name, role, status, created_at, password_set_at
                               FROM users ORDER BY created_at, id""")


def get_domain_limit(conn) -> dict:
    row = one(conn, "SELECT value FROM app_settings WHERE key=:k", k=DOMAIN_KEY)
    value = row["value"] if row else None
    if isinstance(value, str):
        value = json.loads(value)
    return value or {"enabled": False, "domain": ""}


def _render_users(error=None, status=200, link=None, link_user=None, link_expires=None):
    with tx() as conn:
        users = _users(conn)
        limit = get_domain_limit(conn)
    return render_template("users.html", users=users, error=error, link=link, link_user=link_user,
                           link_expires=link_expires, domain_limit=limit, roles=ROLES), status


def _link_url(raw: str) -> str:
    from flask import current_app

    base = current_app.config["SETTINGS"].public_base_url
    path = url_for("auth.set_password", token=raw)
    return (base.rstrip("/") + path) if base else url_for("auth.set_password", token=raw, _external=True)


def _lock_admins(conn):
    # Serialise admin changes so two requests cannot remove the last admin together.
    return all_rows(conn, "SELECT id FROM users WHERE role='admin' AND status='active' ORDER BY id FOR UPDATE")


def _load_user(conn, user_id: int):
    user = one(conn, "SELECT * FROM users WHERE id=:id FOR UPDATE", id=user_id)
    if user is None:
        abort(404)
    return user


@bp.get("/admin/users")
@access(ADMIN)
def users_page():
    return _render_users()


@bp.get("/api/users")
@access(ADMIN)
def api_users():
    with tx() as conn:
        users = _users(conn)
    return jsonify(users=[{"id": u["id"], "email": u["email"], "name": u["display_name"], "role": u["role"],
                           "status": u["status"]} for u in users])


@bp.post("/admin/users")
@access(ADMIN)
def invite():
    email = (request.form.get("email") or "").strip()
    name = (request.form.get("display_name") or "").strip()[:120]
    role = request.form.get("role", "")
    email_norm = auth.normalize_email(email)
    try:
        if not EMAIL_RE.match(email_norm):
            raise Refused("Enter a valid email address.")
        if role not in ROLES:
            raise Refused("Choose a role: Admin or Reviewer.")
        with tx() as conn:
            limit = get_domain_limit(conn)
            if limit.get("enabled") and limit.get("domain"):
                domain = limit["domain"].lower()
                if email_norm.rsplit("@", 1)[1] != domain:
                    raise Refused(f"Invites are limited to the {domain} email domain")
            if scalar(conn, "SELECT 1 FROM users WHERE email_norm=:e", e=email_norm):
                raise Refused(MSG_DUPLICATE, 409)
            t = now()
            user = one(conn, """INSERT INTO users (email, email_norm, display_name, role, status, created_at, updated_at)
                                VALUES (:e, :en, :n, :r, 'invited', :t, :t) RETURNING *""",
                       e=email, en=email_norm, n=name, r=role, t=t)
            raw, expires = auth.issue_link(conn, user["id"], g.cli_user["id"])
            audit.record(conn, action="user.invite", object_type="user", object_id=user["id"], actor=g.cli_user,
                         new={"email": email, "display_name": name, "role": role, "status": "invited"})
            audit.record(conn, action="user.link_issued", object_type="user", object_id=user["id"],
                         actor=g.cli_user, details={"expires_at": expires.isoformat(), "purpose": "invite"})
    except Refused as r:
        return _render_users(error=r.message, status=r.status)
    return _render_users(link=_link_url(raw), link_user=user, link_expires=expires)


@bp.post("/admin/users/<int:user_id>/role")
@access(ADMIN)
def change_role(user_id: int):
    role = request.form.get("role", "")
    try:
        if role not in ROLES:
            raise Refused("Choose a role: Admin or Reviewer.")
        with tx() as conn:
            admins = _lock_admins(conn)
            user = _load_user(conn, user_id)
            if user["role"] == role:
                raise Refused("That user already has this role.")
            if (user["role"] == "admin" and user["status"] == "active"
                    and [a["id"] for a in admins] == [user_id]):
                raise Refused(MSG_LAST_ADMIN)
            run(conn, "UPDATE users SET role=:r, updated_at=:t WHERE id=:id", r=role, t=now(), id=user_id)
            audit.record(conn, action="user.role_change", object_type="user", object_id=user_id, actor=g.cli_user,
                         old={"role": user["role"]}, new={"role": role})
    except Refused as r:
        return _render_users(error=r.message, status=r.status)
    flash(f"{user['email']} is now {role.capitalize()}.")
    return redirect(url_for("users.users_page"))


@bp.post("/admin/users/<int:user_id>/deactivate")
@access(ADMIN)
def deactivate(user_id: int):
    try:
        with tx() as conn:
            admins = _lock_admins(conn)
            user = _load_user(conn, user_id)
            if user["status"] == "deactivated":
                raise Refused("That user is already deactivated.")
            if user["role"] == "admin" and user["status"] == "active" and [a["id"] for a in admins] == [user_id]:
                raise Refused(MSG_LAST_ADMIN)
            t = now()
            run(conn, "UPDATE users SET status='deactivated', deactivated_at=:t, updated_at=:t WHERE id=:id",
                t=t, id=user_id)
            auth.revoke_user_sessions(conn, user_id, "deactivated")
            run(conn, """UPDATE set_password_links SET superseded_at=:t
                          WHERE user_id=:u AND used_at IS NULL AND superseded_at IS NULL""", t=t, u=user_id)
            audit.record(conn, action="user.deactivate", object_type="user", object_id=user_id, actor=g.cli_user,
                         old={"status": user["status"]}, new={"status": "deactivated"})
    except Refused as r:
        return _render_users(error=r.message, status=r.status)
    if user_id == g.cli_user["id"]:
        return redirect(url_for("auth.sign_in"))
    flash(f"{user['email']} was deactivated. Their files, tags and fee decisions stay in the app.")
    return redirect(url_for("users.users_page"))


@bp.post("/admin/users/<int:user_id>/reactivate")
@access(ADMIN)
def reactivate(user_id: int):
    try:
        with tx() as conn:
            user = _load_user(conn, user_id)
            if user["status"] != "deactivated":
                raise Refused("That user is not deactivated.")
            new_status = "active" if user["password_hash"] else "invited"
            run(conn, "UPDATE users SET status=:s, deactivated_at=NULL, updated_at=:t WHERE id=:id",
                s=new_status, t=now(), id=user_id)
            audit.record(conn, action="user.reactivate", object_type="user", object_id=user_id, actor=g.cli_user,
                         old={"status": "deactivated"}, new={"status": new_status})
    except Refused as r:
        return _render_users(error=r.message, status=r.status)
    flash(f"{user['email']} was reactivated.")
    return redirect(url_for("users.users_page"))


@bp.post("/admin/users/<int:user_id>/link")
@access(ADMIN)
def new_link(user_id: int):
    try:
        with tx() as conn:
            user = _load_user(conn, user_id)
            if user["status"] == "deactivated":
                raise Refused("Reactivate this user before issuing a link.")
            raw, expires = auth.issue_link(conn, user_id, g.cli_user["id"])
            audit.record(conn, action="user.link_issued", object_type="user", object_id=user_id, actor=g.cli_user,
                         details={"expires_at": expires.isoformat(),
                                  "purpose": "invite" if user["status"] == "invited" else "reset"})
    except Refused as r:
        return _render_users(error=r.message, status=r.status)
    return _render_users(link=_link_url(raw), link_user=user, link_expires=expires)


@bp.route("/admin/settings", methods=["GET", "POST"])
@access(ADMIN)
def settings_page():
    if request.method == "GET":
        with tx() as conn:
            limit = get_domain_limit(conn)
        return render_template("settings.html", domain_limit=limit)
    enabled = request.form.get("enabled") == "on"
    domain = (request.form.get("domain") or "").strip().lower().lstrip("@")
    if enabled and not DOMAIN_RE.match(domain):
        with tx() as conn:
            limit = get_domain_limit(conn)
        return render_template("settings.html", domain_limit=limit,
                               error="Enter an email domain such as example.com."), 400
    new = {"enabled": enabled, "domain": domain if enabled else ""}
    with tx() as conn:
        old = get_domain_limit(conn)
        if old != new:
            run(conn, """INSERT INTO app_settings (key, value, updated_at, updated_by)
                         VALUES (:k, CAST(:v AS jsonb), :t, :u)
                         ON CONFLICT (key) DO UPDATE SET value=EXCLUDED.value, updated_at=EXCLUDED.updated_at,
                                                         updated_by=EXCLUDED.updated_by""",
                k=DOMAIN_KEY, v=json.dumps(new), t=now(), u=g.cli_user["id"])
            audit.record(conn, action="settings.change", object_type="setting", object_id=DOMAIN_KEY,
                         actor=g.cli_user, old=old, new=new)
    flash("Settings saved.")
    return redirect(url_for("users.settings_page"))
