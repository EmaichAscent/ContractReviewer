"""Document library (CLI-US-008 to CLI-US-017 and CLI-US-021).

Replaces the Release 0A single-file upload. Every route declares a role.
"""
from __future__ import annotations

from flask import (Blueprint, current_app, flash, g, jsonify, redirect, render_template, request,
                   send_file, url_for)

from .. import audit, storage
from ..access import ADMIN, STAFF, access
from ..db import all_rows, one, tx
from ..processing import Processing
from ..records import (Classification, ClientDirectory, LibraryCatalog, LibraryFiles, PackageRole,
                       UploadService)
from ..usstates import UsState

bp = Blueprint("library", __name__)


def _wants_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _hidden_form():
    items = []
    for key in request.form:
        if key in ("csrf_token", "confirm"):
            continue
        for value in request.form.getlist(key):
            items.append((key, value))
    return items


def _finish(result, redirect_to: str, title: str = "Not saved"):
    if result.confirm_message:
        if _wants_json():
            return jsonify(confirm=result.confirm_message, files=result.confirm_files), 200
        return render_template("confirm.html", message=result.confirm_message, files=result.confirm_files,
                               action=request.path, hidden=_hidden_form()), 200
    if not result.ok:
        if _wants_json():
            return jsonify(error=result.message), result.status
        return render_template("message.html", title=title, message=result.message), result.status
    if _wants_json():
        return jsonify(ok=True)
    return redirect(redirect_to)


def _not_found():
    return render_template("message.html", title="File not found", message="File not found"), 404


@bp.get("/library")
@access(STAFF)
def library():
    with tx() as conn:
        page = LibraryCatalog.page(conn, request.args)
        clients = ClientDirectory.list_all(conn)
        waiting = Processing.waiting_count(conn)
        from ..duplicates import NearDuplicates
        for row in page["rows"]:
            row["duplicate_flags"] = NearDuplicates.flags_for(conn, row["id"])
    kept = {key: value for key, value in request.args.items() if key != "page" and value}

    def page_url(number):
        return url_for("library.library", page=number, **kept)

    return render_template(
        "library.html", page=page, clients=clients, states=UsState.ALL,
        classifications=Classification.CHOICES, page_url=page_url,
        unclassified=Classification.LABELS[Classification.UNCLASSIFIED],
        waiting=waiting,
    )


@bp.get("/api/files")
@access(STAFF)
def api_files():
    with tx() as conn:
        files = LibraryCatalog.active_files(conn)
    return jsonify(files=[{
        "id": row["id"], "name": row["original_name"], "size_bytes": row["size_bytes"],
        "uploaded_by": row["uploaded_by_email"], "uploaded_at": row["uploaded_at"].isoformat(),
    } for row in files])


@bp.post("/api/files")
@access(STAFF)
def upload_api():
    uploaded = request.files.get("file")
    name = uploaded.filename if uploaded else ""
    if not uploaded or not (name or "").strip():
        return jsonify(_one_refused("", "Choose a file to upload."))
    result = UploadService.store_one(uploaded.stream, name, g.cli_user, uploaded.mimetype)
    return jsonify(result)


def _one_refused(name, message):
    return {"outcome": "refused", "name": name, "message": message, "file_id": None,
            "duplicate_of_url": None, "duplicate_of_name": None, "duplicate_uploaded": None, "status": None}


@bp.post("/files/upload")
@access(STAFF)
def upload():
    files = [item for item in request.files.getlist("file") if item and (item.filename or "").strip()]
    if not files:
        flash("Choose a file to upload.")
        return redirect(url_for("library.library"))
    if len(files) > UploadService.MAX_FILES:
        return render_template("message.html", title="Too many files",
                               message="A batch can hold up to 50 files."), 400
    results = [UploadService.store_one(item.stream, item.filename, g.cli_user, item.mimetype) for item in files]
    summary = UploadService.summary(results)
    if len(results) == 1 and results[0]["outcome"] == "stored" and not _wants_json():
        flash(f"Uploaded {results[0]['name']}.")
        return redirect(url_for("library.library"))
    if _wants_json():
        return jsonify(results=results, summary=summary)
    return render_template("upload_results.html", results=results, summary=summary)


@bp.get("/files/<int:file_id>")
@access(STAFF)
def detail(file_id: int):
    with tx() as conn:
        item = LibraryCatalog.one(conn, file_id)
        if item is None:
            return _not_found()
        clients = ClientDirectory.list_all(conn)
        agreements = []
        if item["show_attach"]:
            agreements = all_rows(conn, """SELECT id, original_name FROM stored_files
                                            WHERE attached_to IS NULL AND classification = 'agreement'
                                              AND removed_at IS NULL AND id <> :id
                                            ORDER BY lower(original_name), id""", id=file_id)
        from ..duplicates import NearDuplicates
        from ..extract import FeeExtractor
        from ..suggest import DateSuggest
        flags = NearDuplicates.flags_for(conn, file_id)
        fees = FeeExtractor.current_fees(conn, file_id)
        date_labels = DateSuggest.labels(item.get("suggested_dates") or [])
    return render_template("file_detail.html", item=item, clients=clients, states=UsState.ALL,
                           classifications=Classification.CHOICES, roles=PackageRole.CHOICES,
                           agreements=agreements, flags=flags, fees=fees, date_labels=date_labels)


@bp.get("/files/<int:file_id>/download")
@access(STAFF)
def download(file_id: int):
    with tx() as conn:
        row = one(conn, "SELECT * FROM stored_files WHERE id=:id AND removed_at IS NULL", id=file_id)
        if row is None:
            return _not_found()
        path = storage.open_path(current_app.extensions["feebench_storage"], row["storage_key"])
        if not path.exists():
            return _not_found()
        audit.record(conn, action="file.download", object_type="file", object_id=file_id, actor=g.cli_user)
    return send_file(path, as_attachment=True, download_name=row["original_name"], mimetype=row["content_type"])


@bp.post("/files/<int:file_id>/classification")
@access(STAFF)
def classify_one(file_id: int):
    with tx() as conn:
        result = LibraryFiles.classify(conn, [file_id], request.form.get("classification"),
                                       request.form.get("confirm"), g.cli_user)
    return _finish(result, url_for("library.detail", file_id=file_id))


@bp.post("/files/classify")
@access(STAFF)
def classify_many():
    with tx() as conn:
        result = LibraryFiles.classify(conn, request.form.getlist("file_id"), request.form.get("classification"),
                                       request.form.get("confirm"), g.cli_user)
    return _finish(result, url_for("library.library"))


@bp.post("/files/<int:file_id>/attach")
@access(STAFF)
def attach(file_id: int):
    with tx() as conn:
        result = LibraryFiles.attach(conn, file_id, request.form.get("main_id"), request.form.get("role"), g.cli_user)
    return _finish(result, url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/detach")
@access(STAFF)
def detach(file_id: int):
    with tx() as conn:
        result = LibraryFiles.detach(conn, file_id, g.cli_user)
    return _finish(result, url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/client")
@access(STAFF)
def set_client(file_id: int):
    with tx() as conn:
        result = LibraryFiles.set_client(conn, file_id, request.form.get("client_id"), request.form.get("new_name"),
                                         request.form.get("new_city"), request.form.get("new_state"), g.cli_user)
    return _finish(result, url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/contract-date")
@access(STAFF)
def set_contract_date(file_id: int):
    with tx() as conn:
        result = LibraryFiles.set_contract_date(
            conn, file_id, request.form.get("precision"), request.form.get("contract_date"),
            request.form.get("contract_year"), request.form.get("date_type"), g.cli_user)
    return _finish(result, url_for("library.detail", file_id=file_id))


@bp.post("/files/<int:file_id>/remove")
@access(ADMIN)
def remove(file_id: int):
    with tx() as conn:
        result = LibraryFiles.remove(conn, file_id, request.form.get("reason"), request.form.get("confirm"),
                                     g.cli_user)
    if result.confirm_message:
        return _finish(result, url_for("library.detail", file_id=file_id))
    if not result.ok:
        return _finish(result, url_for("library.detail", file_id=file_id))
    return render_template("message.html", title="File removed", message=result.message,
                           back=url_for("library.library")), 200


@bp.post("/files/<int:file_id>/restore")
@access(ADMIN)
def restore(file_id: int):
    with tx() as conn:
        result = LibraryFiles.restore(conn, file_id, g.cli_user)
    if not result.ok:
        return _finish(result, url_for("library.detail", file_id=file_id))
    return render_template("message.html", title="File restored", message=result.message,
                           back=url_for("library.detail", file_id=file_id)), 200
