"""Unit bases and fee types (CLI-US-022 to CLI-US-025)."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for

from ..access import ADMIN, STAFF, access
from ..catalog import FeeTypeCatalog, UnitBasisCatalog
from ..db import tx

bp = Blueprint("catalog", __name__)


def _fail(result, title="Not saved"):
    return render_template("message.html", title=title, message=result.message), result.status


@bp.get("/fee-types")
@access(STAFF)
def fee_types_page():
    with tx() as conn:
        groups = FeeTypeCatalog.grouped(conn)
    return render_template("fee_types.html", groups=groups, editable=False)


@bp.get("/admin/fee-types")
@access(ADMIN)
def admin_fee_types():
    with tx() as conn:
        groups = FeeTypeCatalog.grouped(conn)
        unit_bases = UnitBasisCatalog.choices(conn)
        active_groups = FeeTypeCatalog.active_groups(conn)
    return render_template("fee_types.html", groups=groups, editable=True,
                           unit_bases=unit_bases, active_groups=active_groups)


@bp.get("/unit-bases")
@access(STAFF)
def unit_bases_page():
    with tx() as conn:
        rows = UnitBasisCatalog.list_all(conn)
    return render_template("unit_bases.html", rows=rows, editable=g.cli_user["role"] == "admin")


@bp.post("/admin/unit-bases")
@access(ADMIN)
def add_unit_basis():
    with tx() as conn:
        result = UnitBasisCatalog.add(conn, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.unit_bases_page"))


@bp.post("/admin/unit-bases/<int:basis_id>/rename")
@access(ADMIN)
def rename_unit_basis(basis_id: int):
    with tx() as conn:
        result = UnitBasisCatalog.rename(conn, basis_id, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.unit_bases_page"))


@bp.post("/admin/unit-bases/<int:basis_id>/retire")
@access(ADMIN)
def retire_unit_basis(basis_id: int):
    with tx() as conn:
        result = UnitBasisCatalog.retire(conn, basis_id, g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.unit_bases_page"))


@bp.post("/admin/fee-types")
@access(ADMIN)
def add_fee_type():
    with tx() as conn:
        result = FeeTypeCatalog.add_type(
            conn, request.form.get("group_id"), request.form.get("name"),
            request.form.get("unit_basis_id"), request.form.get("tiered"),
            request.form.get("notes"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/rename")
@access(ADMIN)
def rename_fee_type(type_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.rename_type(conn, type_id, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/move")
@access(ADMIN)
def move_fee_type(type_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.move_type(conn, type_id, request.form.get("group_id"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/retire")
@access(ADMIN)
def retire_fee_type(type_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.retire_type(conn, type_id, g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/unretire")
@access(ADMIN)
def unretire_fee_type(type_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.unretire_type(conn, type_id, g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-groups")
@access(ADMIN)
def add_fee_group():
    with tx() as conn:
        result = FeeTypeCatalog.add_group(conn, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-groups/<int:group_id>/rename")
@access(ADMIN)
def rename_fee_group(group_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.rename_group(conn, group_id, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-groups/<int:group_id>/retire")
@access(ADMIN)
def retire_fee_group(group_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.retire_group(conn, group_id, g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/aliases")
@access(ADMIN)
def add_alias(type_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.add_alias(conn, type_id, request.form.get("name"), g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))


@bp.post("/admin/fee-types/<int:type_id>/aliases/<int:alias_id>/remove")
@access(ADMIN)
def remove_alias(type_id: int, alias_id: int):
    with tx() as conn:
        result = FeeTypeCatalog.remove_alias(conn, type_id, alias_id, g.cli_user)
    if not result.ok:
        return _fail(result)
    return redirect(url_for("catalog.admin_fee_types"))
