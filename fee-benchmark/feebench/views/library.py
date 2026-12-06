from __future__ import annotations

from pathlib import Path

from flask import (Blueprint, abort, current_app, flash, g, jsonify, redirect, render_template,
                   request, send_file, url_for)

from .. import audit, storage
from ..access import ADMIN, STAFF, access
from ..db import all_rows, one, run, tx
from ..timeutil import now

bp = Blueprint("library", __name__)

# Minimal storage foundation for CLI-US-001 (isolation and private access).
# The full upload story (formats, scans, duplicates) replaces these rules later.
ALLOWED_EXTENSIONS = {".pdf", ".doc", ".docx", ".xlsx"}


def _root() -> Path:
    return current_app.extensions["feebench_storage"]


def _active_files(conn):
    return all_rows(conn, """SELECT f.id, f.original_name, f.size_bytes, f.uploaded_at, u.email AS uploaded_by_email
                               FROM stored_files f JOIN users u ON u.id = f.uploaded_by
                              WHERE f.removed_at IS NULL ORDER BY f.uploaded_at DESC, f.id DESC""")


@bp.get("/library")
@access(STAFF)
def library():
    with tx() as conn:
        files = _active_files(conn)
    return render_template("library.html", files=files)


@bp.get("/api/files")
@access(STAFF)
def api_files():
    with tx() as conn:
        files = _active_files(conn)
    return jsonify(files=[{"id": f["id"], "name": f["original_name"], "size_bytes": f["size_bytes"],
                           "uploaded_by": f["uploaded_by_email"], "uploaded_at": f["uploaded_at"].isoformat()}
                          for f in files])


@bp.post("/files/upload")
@access(STAFF)
def upload():
    f = request.files.get("file")
    name = (f.filename or "").strip() if f else ""
    if not f or not name:
        flash("Choose a file to upload.")
        return redirect(url_for("library.library"))
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        flash("Only PDF, Word (.doc, .docx) and Excel (.xlsx) files can be uploaded.")
        return redirect(url_for("library.library"))
    key, size, sha = storage.save(_root(), f.stream)
    try:
        with tx() as conn:
            row = one(conn, """INSERT INTO stored_files (original_name, content_type, size_bytes, sha256,
                                                         storage_key, uploaded_by)
                               VALUES (:n, :c, :s, :h, :k, :u) RETURNING id""",
                      n=name[:255], c=f.mimetype or "application/octet-stream", s=size, h=sha, k=key,
                      u=g.cli_user["id"])
            audit.record(conn, action="file.upload", object_type="file", object_id=row["id"], actor=g.cli_user,
                         new={"name": name[:255], "size_bytes": size, "sha256": sha})
    except Exception:
        storage.delete_object(_root(), key)  # no orphan bytes if the database save failed
        raise
    flash(f"Uploaded {name}.")
    return redirect(url_for("library.library"))


@bp.get("/files/<int:file_id>/download")
@access(STAFF)
def download(file_id: int):
    with tx() as conn:
        f = one(conn, "SELECT * FROM stored_files WHERE id=:id AND removed_at IS NULL", id=file_id)
        if f is None:
            abort(404)
        audit.record(conn, action="file.download", object_type="file", object_id=file_id, actor=g.cli_user)
    return send_file(storage.open_path(_root(), f["storage_key"]), as_attachment=True,
                     download_name=f["original_name"], mimetype=f["content_type"])


@bp.post("/files/<int:file_id>/remove")
@access(ADMIN)
def remove(file_id: int):
    with tx() as conn:
        f = one(conn, "SELECT * FROM stored_files WHERE id=:id AND removed_at IS NULL FOR UPDATE", id=file_id)
        if f is None:
            abort(404)
        run(conn, "UPDATE stored_files SET removed_at=:t, removed_by=:u WHERE id=:id",
            t=now(), u=g.cli_user["id"], id=file_id)
        audit.record(conn, action="file.remove", object_type="file", object_id=file_id, actor=g.cli_user,
                     old={"removed": False}, new={"removed": True}, details={"name": f["original_name"]})
    return render_template("message.html", title="File removed",
                           message=f"{f['original_name']} was removed from the library.",
                           back=url_for("library.library"))
