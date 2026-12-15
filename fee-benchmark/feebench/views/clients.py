"""Admin edits to a client's name and address (CLI-US-013). Reviewers get 403."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for

from ..access import ADMIN, access
from ..db import tx
from ..records import ClientDirectory
from ..usstates import UsState

bp = Blueprint("clients", __name__)


@bp.route("/admin/clients/<int:client_id>", methods=["GET", "POST"])
@access(ADMIN)
def client_page(client_id: int):
    if request.method == "POST":
        with tx() as conn:
            result = ClientDirectory.update(conn, client_id, request.form.get("name"), request.form.get("city"),
                                            request.form.get("state"), g.cli_user)
        if not result.ok:
            return render_template("message.html", title="Not saved", message=result.message), result.status
        return redirect(url_for("clients.client_page", client_id=client_id))
    with tx() as conn:
        client = ClientDirectory.get(conn, client_id)
    if client is None:
        return render_template("message.html", title="Not found", message="Client not found."), 404
    return render_template("client.html", client=client, states=UsState.ALL)
