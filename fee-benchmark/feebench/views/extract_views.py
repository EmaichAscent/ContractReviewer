"""Read-only fee list, rematch, duplicate resolution, and suggestion actions (Release 1B)."""
from __future__ import annotations

from flask import Blueprint, flash, g, redirect, render_template, request, url_for

from ..access import ADMIN, STAFF, access
from ..db import tx
from ..duplicates import NearDuplicates
from ..extract import FeeExtractor
from ..matching import FeeMatcher
from ..records import LibraryCatalog
from ..suggest import ClassificationSuggest, DateSuggest

bp = Blueprint("extract_views", __name__)


def _missing():
    return render_template("message.html", title="File not found", message="File not found"), 404


@bp.get("/files/<int:file_id>/fees")
@access(STAFF)
def file_fees(file_id: int):
    with tx() as conn:
        item = LibraryCatalog.one(conn, file_id)
        if item is None or item["removed"]:
            return _missing()
        fees = FeeExtractor.current_fees(conn, file_id)
        for fee in fees:
            from ..fees import FeeBook
            full = FeeBook.get(conn, fee["id"])
            fee["tiers"] = full["tiers"] if full else []
    return render_template("file_fees.html", item=item, fees=fees)


@bp.post("/admin/fees/rematch")
@access(ADMIN)
def rematch():
    with tx() as conn:
        result = FeeMatcher.rematch_unmapped(conn, g.cli_user)
    flash(result.message)
    return redirect(url_for("fees.fee_list"))


@bp.post("/files/<int:file_id>/duplicate/not")
@access(STAFF)
def not_duplicate(file_id: int):
    with tx() as conn:
        result = NearDuplicates.not_duplicate(conn, file_id, g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/duplicate/exclude")
@access(STAFF)
def exclude_duplicate(file_id: int):
    with tx() as conn:
        result = NearDuplicates.exclude(conn, file_id, g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/duplicate/undo")
@access(STAFF)
def undo_duplicate(file_id: int):
    with tx() as conn:
        result = NearDuplicates.undo(conn, file_id, g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/suggestion/classification")
@access(STAFF)
def accept_classification(file_id: int):
    with tx() as conn:
        result = ClassificationSuggest.accept(conn, file_id, g.cli_user, request.form.get("confirm"))
    if result.confirm_message:
        return render_template("confirm.html", message=result.confirm_message, files=result.confirm_files,
                               action=request.path, hidden=[])
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/suggestion/date")
@access(STAFF)
def accept_date(file_id: int):
    with tx() as conn:
        result = DateSuggest.accept(conn, file_id, request.form.get("iso"), g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/suggestion/date/ignore")
@access(STAFF)
def ignore_date(file_id: int):
    with tx() as conn:
        result = DateSuggest.ignore(conn, file_id, g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))
