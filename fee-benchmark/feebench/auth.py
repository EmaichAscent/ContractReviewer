"""Sign-in, sessions, lockout and one-time set-password links (CLI-US-002, CLI-US-003)."""
from __future__ import annotations

from datetime import timedelta

from flask import current_app, g, request

from . import audit
from .db import one, run, tx
from .security import hash_password, new_token, token_hash, verify_password
from .timeutil import now

COOKIE = "cli_fb_session"
LOCK_FAILURES = 5
LOCK_WINDOW = timedelta(minutes=15)
LOCK_DURATION = timedelta(minutes=15)
LINK_TTL = timedelta(hours=24)

MSG_BAD_CREDENTIALS = "Email or password is incorrect"
MSG_LOCKED = "Too many attempts. Try again in 15 minutes"
MSG_LINK_EXPIRED = "This link has expired"


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


# ---------------------------------------------------------------- sessions

def current_user():
    """The signed-in user for this request, re-read from the database on every
    request so role changes apply at once (CLI-US-003 AC5) and deactivation ends
    the session at once (AC6). Applies the idle timeout (CLI-US-002 AC4)."""
    if "cli_user" in g:
        return g.cli_user
    g.cli_user = None
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    t = now()
    idle = timedelta(minutes=current_app.config["SETTINGS"].idle_minutes)
    with tx() as conn:
        row = one(
            conn,
            """SELECT s.id AS session_id, s.last_seen_at, u.id, u.email, u.display_name, u.role, u.status
                 FROM user_sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = :h AND s.revoked_at IS NULL""",
            h=token_hash(raw),
        )
        if row is None:
            return None
        reason = None
        if row["status"] != "active":
            reason = "deactivated"
        elif t - row["last_seen_at"] > idle:
            reason = "idle"
        if reason:
            run(conn, "UPDATE user_sessions SET revoked_at=:t, revoked_reason=:r WHERE id=:id",
                t=t, r=reason, id=row["session_id"])
            audit.record(conn, action="auth.session_ended", object_type="session",
                         object_id=row["session_id"], actor=row, details={"reason": reason})
            g.session_end_reason = reason
            return None
        run(conn, "UPDATE user_sessions SET last_seen_at=:t WHERE id=:id", t=t, id=row["session_id"])
    g.cli_user = {k: row[k] for k in ("id", "email", "display_name", "role", "status", "session_id")}
    return g.cli_user


def start_session(conn, user_id: int) -> str:
    raw = new_token()
    t = now()
    run(conn, """INSERT INTO user_sessions (token_hash, user_id, created_at, last_seen_at)
                 VALUES (:h, :u, :t, :t)""", h=token_hash(raw), u=user_id, t=t)
    return raw


def revoke_user_sessions(conn, user_id: int, reason: str, except_session: int | None = None):
    run(conn, """UPDATE user_sessions SET revoked_at=:t, revoked_reason=:r
                  WHERE user_id=:u AND revoked_at IS NULL AND (CAST(:keep AS bigint) IS NULL OR id <> CAST(:keep AS bigint))""",
        t=now(), r=reason, u=user_id, keep=except_session)


def set_cookie_on(resp, raw_token: str):
    s = current_app.config["SETTINGS"]
    resp.set_cookie(COOKIE, raw_token, httponly=True, secure=s.force_https, samesite="Lax", path="/")
    return resp


def clear_cookie_on(resp):
    if request.cookies.get(COOKIE):
        s = current_app.config["SETTINGS"]
        resp.delete_cookie(COOKIE, path="/", secure=s.force_https, httponly=True, samesite="Lax")
    return resp


# ---------------------------------------------------------------- sign-in

class SignInResult:
    def __init__(self, ok: bool, message: str | None = None, token: str | None = None):
        self.ok, self.message, self.token = ok, message, token


def sign_in(email: str, password: str) -> SignInResult:
    email_norm = normalize_email(email)
    t = now()
    with tx() as conn:
        throttle = one(conn, "SELECT * FROM login_throttle WHERE email_norm=:e FOR UPDATE", e=email_norm)
        user = one(conn, "SELECT * FROM users WHERE email_norm=:e", e=email_norm)
        if throttle and throttle["locked_until"] and throttle["locked_until"] > t:
            audit.record(conn, action="auth.sign_in_locked", object_type="user",
                         object_id=user["id"] if user else None, actor=user if user else None,
                         actor_email=None if user else email_norm)
            return SignInResult(False, MSG_LOCKED)

        password_ok = verify_password(user["password_hash"] if user else None, password)
        if user and user["status"] == "active" and password_ok:
            run(conn, "DELETE FROM login_throttle WHERE email_norm=:e", e=email_norm)
            raw = start_session(conn, user["id"])
            audit.record(conn, action="auth.sign_in", object_type="user", object_id=user["id"], actor=user)
            return SignInResult(True, token=raw)

        # Failure: same message whether the email is unknown, the password is
        # wrong, the account is invited or deactivated.
        if throttle and throttle["window_started_at"] > t - LOCK_WINDOW:
            failures, window = throttle["failures"] + 1, throttle["window_started_at"]
        else:
            failures, window = 1, t
        locked_until = t + LOCK_DURATION if failures >= LOCK_FAILURES else None
        run(conn, """INSERT INTO login_throttle (email_norm, failures, window_started_at, locked_until)
                     VALUES (:e, :f, :w, :l)
                     ON CONFLICT (email_norm) DO UPDATE
                       SET failures=:f, window_started_at=:w, locked_until=:l""",
            e=email_norm, f=failures, w=window, l=locked_until)
        if user is None:
            reason = "unknown_email"
        elif user["status"] != "active":
            reason = f"account_{user['status']}"
        else:
            reason = "wrong_password"
        audit.record(conn, action="auth.sign_in_failed", object_type="user",
                     object_id=user["id"] if user else None, actor=user if user else None,
                     actor_email=None if user else email_norm,
                     details={"reason": reason, "failures_in_window": failures})
        if locked_until:
            audit.record(conn, action="auth.lockout", object_type="user",
                         object_id=user["id"] if user else None, actor=user if user else None,
                         actor_email=None if user else email_norm,
                         details={"locked_until": locked_until.isoformat(), "failures": failures})
        return SignInResult(False, MSG_BAD_CREDENTIALS)


def sign_out(user: dict) -> None:
    with tx() as conn:
        run(conn, "UPDATE user_sessions SET revoked_at=:t, revoked_reason='sign_out' WHERE id=:id",
            t=now(), id=user["session_id"])
        audit.record(conn, action="auth.sign_out", object_type="user", object_id=user["id"], actor=user)


# ---------------------------------------------------------------- one-time links

def issue_link(conn, user_id: int, created_by: int | None) -> tuple[str, object]:
    """Create a new one-time set-password link; any older unused link stops working (AC8)."""
    t = now()
    run(conn, """UPDATE set_password_links SET superseded_at=:t
                  WHERE user_id=:u AND used_at IS NULL AND superseded_at IS NULL""", t=t, u=user_id)
    raw = new_token()
    expires = t + LINK_TTL
    run(conn, """INSERT INTO set_password_links (user_id, token_hash, created_at, expires_at, created_by)
                 VALUES (:u, :h, :t, :x, :c)""", u=user_id, h=token_hash(raw), t=t, x=expires, c=created_by)
    return raw, expires


def find_valid_link(conn, raw: str, lock: bool = False):
    sql = """SELECT l.*, u.status AS user_status, u.email, u.display_name
               FROM set_password_links l JOIN users u ON u.id = l.user_id
              WHERE l.token_hash = :h"""
    if lock:
        sql += " FOR UPDATE OF l"
    link = one(conn, sql, h=token_hash(raw or ""))
    if (link is None or link["used_at"] is not None or link["superseded_at"] is not None
            or link["expires_at"] <= now() or link["user_status"] == "deactivated"):
        return None
    return link


def use_link(raw: str, password: str) -> dict | None:
    """Set the password through a valid link. Returns the user, or None if the link is not valid."""
    t = now()
    with tx() as conn:
        link = find_valid_link(conn, raw, lock=True)
        if link is None:
            return None
        user = one(conn, "SELECT * FROM users WHERE id=:id FOR UPDATE", id=link["user_id"])
        new_status = "active" if user["status"] == "invited" else user["status"]
        run(conn, """UPDATE users SET password_hash=:p, password_set_at=:t, status=:s, updated_at=:t
                      WHERE id=:id""", p=hash_password(password), t=t, s=new_status, id=user["id"])
        run(conn, "UPDATE set_password_links SET used_at=:t WHERE id=:id", t=t, id=link["id"])
        revoke_user_sessions(conn, user["id"], "password_set")
        run(conn, "DELETE FROM login_throttle WHERE email_norm=:e", e=user["email_norm"])
        audit.record(conn, action="user.password_set", object_type="user", object_id=user["id"],
                     actor=user, old={"status": user["status"]}, new={"status": new_status},
                     details={"link_id": link["id"]})
        return user
