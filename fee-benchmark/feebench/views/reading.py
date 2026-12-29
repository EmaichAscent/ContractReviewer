"""Saved page text, sheet tables, retry, and Read existing files (CLI-US-027 to CLI-US-031)."""
from __future__ import annotations

from flask import Blueprint, g, redirect, render_template, request, url_for

from ..access import ADMIN, STAFF, access
from ..db import all_rows, one, tx
from ..processing import Processing
from ..records import LibraryCatalog

bp = Blueprint("reading", __name__)


def _missing():
    return render_template("message.html", title="File not found", message="File not found"), 404


@bp.get("/files/<int:file_id>/text")
@access(STAFF)
def file_text(file_id: int):
    with tx() as conn:
        item = LibraryCatalog.one(conn, file_id)
        if item is None or item["removed"]:
            return _missing()
        pages = all_rows(conn, "SELECT * FROM file_pages WHERE file_id=:id ORDER BY page_number", id=file_id)
        tables = all_rows(conn, "SELECT * FROM file_tables WHERE file_id=:id ORDER BY table_index", id=file_id)
        sheets = all_rows(conn, "SELECT * FROM file_sheets WHERE file_id=:id ORDER BY id", id=file_id)
    return render_template("file_text.html", item=item, pages=pages, tables=tables, sheets=sheets)


@bp.get("/files/<int:file_id>/pages/<int:page_number>")
@access(STAFF)
def file_page(file_id: int, page_number: int):
    with tx() as conn:
        item = LibraryCatalog.one(conn, file_id)
        if item is None or item["removed"]:
            return _missing()
        page = one(conn, "SELECT * FROM file_pages WHERE file_id=:id AND page_number=:n",
                   id=file_id, n=page_number)
        if page is None:
            return _missing()
    return render_template("file_page.html", item=item, page=page)


@bp.get("/files/<int:file_id>/sheets/<sheet_name>")
@access(STAFF)
def file_sheet(file_id: int, sheet_name: str):
    with tx() as conn:
        item = LibraryCatalog.one(conn, file_id)
        if item is None or item["removed"]:
            return _missing()
        sheet = one(conn, "SELECT * FROM file_sheets WHERE file_id=:id AND sheet_name=:n",
                    id=file_id, n=sheet_name)
        if sheet is None or sheet["hidden"]:
            return _missing()
    return render_template("file_sheet.html", item=item, sheet=sheet)


@bp.post("/files/<int:file_id>/retry")
@access(STAFF)
def retry_file(file_id: int):
    with tx() as conn:
        result = Processing.retry(conn, file_id, g.cli_user)
    if not result.ok:
        return render_template("message.html", title="Not saved", message=result.message), result.status
    return redirect(url_for("library.detail", file_id=file_id))


@bp.post("/library/read-existing")
@access(ADMIN)
def read_existing():
    with tx() as conn:
        result = Processing.read_existing(conn, g.cli_user)
    return render_template("message.html", title="Read existing files", message=result.message,
                           back=url_for("library.library")), 200
