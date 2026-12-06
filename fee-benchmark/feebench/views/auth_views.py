from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from .. import auth
from ..access import PUBLIC, STAFF, access
from ..db import tx
from ..security import password_problem

bp = Blueprint("auth", __name__)


def _safe_next(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//") and "\\" not in value:
        return value
    return url_for("library.library")


@bp.get("/")
@access(STAFF)
def home():
    return redirect(url_for("library.library"))


@bp.route("/sign-in", methods=["GET", "POST"])
@access(PUBLIC)
def sign_in():
    nxt = request.values.get("next")
    if request.method == "GET":
        info = None
        if request.args.get("reason") == "signed_out":
            info = "You have signed out."
        return render_template("sign_in.html", next=nxt, info=info)
    result = auth.sign_in(request.form.get("email", ""), request.form.get("password", ""))
    if not result.ok:
        return render_template("sign_in.html", next=nxt, error=result.message,
                               email=request.form.get("email", "")), 401
    resp = redirect(_safe_next(nxt))
    return auth.set_cookie_on(resp, result.token)


@bp.post("/sign-out")
@access(STAFF)
def sign_out():
    auth.sign_out(g.cli_user)
    resp = redirect(url_for("auth.sign_in", reason="signed_out"))
    resp.delete_cookie(auth.COOKIE, path="/")
    return resp


@bp.route("/set-password/<token>", methods=["GET", "POST"])
@access(PUBLIC)
def set_password(token):
    with tx() as conn:
        link = auth.find_valid_link(conn, token)
    if link is None:
        return render_template("message.html", title="Link expired", message=auth.MSG_LINK_EXPIRED), 410
    if request.method == "GET":
        return render_template("set_password.html", email=link["email"])
    password = request.form.get("password", "")
    problem = password_problem(password, request.form.get("confirm", ""))
    if problem:
        return render_template("set_password.html", email=link["email"], error=problem), 400
    user = auth.use_link(token, password)
    if user is None:
        return render_template("message.html", title="Link expired", message=auth.MSG_LINK_EXPIRED), 410
    flash("Your password is set. Sign in with your email and new password.")
    return redirect(url_for("auth.sign_in"))
