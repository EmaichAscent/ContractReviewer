"""Fee records (CLI-US-026). Fees are never deleted."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for

from ..access import STAFF, access
from ..catalog import FeeTypeCatalog, UnitBasisCatalog
from ..db import tx
from ..fees import AMOUNT_KINDS, STAFF_STATES, FeeBook

bp = Blueprint("fees", __name__)


def _form():
    data = request.form.to_dict()
    data["tier_lower"] = request.form.getlist("tier_lower")
    data["tier_upper"] = request.form.getlist("tier_upper")
    data["tier_rate"] = request.form.getlist("tier_rate")
    return data


@bp.get("/fees")
@access(STAFF)
def fee_list():
    with tx() as conn:
        rows = FeeBook.list_all(conn)
        types = FeeTypeCatalog.mapping_choices(conn)
        units = UnitBasisCatalog.choices(conn)
    return render_template("fees.html", rows=rows, types=types, units=units,
                           kinds=AMOUNT_KINDS, states=STAFF_STATES)


@bp.post("/fees")
@access(STAFF)
def fee_create():
    with tx() as conn:
        row, result = FeeBook.create(conn, _form(), g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("fees.fee_detail", fee_id=row["id"]))


@bp.get("/fees/<int:fee_id>")
@access(STAFF)
def fee_detail(fee_id: int):
    with tx() as conn:
        row = FeeBook.get(conn, fee_id)
        if row is None:
            return render_template("message.html", title="Not found", message="Fee not found."), 404
        types = FeeTypeCatalog.mapping_choices(conn)
        units = UnitBasisCatalog.choices(conn)
        if row["unit_basis_id"] and all(item["id"] != row["unit_basis_id"] for item in units):
            current = UnitBasisCatalog.list_all(conn)
            units = [item for item in current if item["id"] == row["unit_basis_id"]] + units
        if row["fee_type_id"] and all(item["id"] != row["fee_type_id"] for item in types):
            types = [{"id": row["fee_type_id"], "name": row["fee_type_name"], "group_name": ""}] + types
    return render_template("fee_detail.html", fee=row, types=types, units=units,
                           kinds=AMOUNT_KINDS, states=STAFF_STATES)


@bp.post("/fees/<int:fee_id>")
@access(STAFF)
def fee_edit(fee_id: int):
    with tx() as conn:
        result = FeeBook.update(conn, fee_id, _form(), g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    if getattr(result, "warning", None):
        from flask import flash
        flash(result.warning)
    return redirect(url_for("fees.fee_detail", fee_id=fee_id))


@bp.post("/fees/<int:fee_id>/state")
@access(STAFF)
def fee_state(fee_id: int):
    with tx() as conn:
        result = FeeBook.set_state(conn, fee_id, request.form.get("state"), g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("fees.fee_detail", fee_id=fee_id))
