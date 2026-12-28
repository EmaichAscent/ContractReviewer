"""Helpers for Release 1A reading tests."""
from __future__ import annotations

from sqlalchemy import text

from feebench.processing import Processing


def drain(app):
    return Processing.drain(app)


def file_row(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return dict(conn.execute(text("SELECT * FROM stored_files WHERE id=:id"), {"id": file_id}).mappings().one())


def pages(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT * FROM file_pages WHERE file_id=:id ORDER BY page_number"), {"id": file_id})]


def events(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return [r[0] for r in conn.execute(
            text("SELECT status FROM file_processing_events WHERE file_id=:id ORDER BY id"), {"id": file_id})]


def store(client, name, data):
    from conftest import post_files

    response = post_files(client, [(name, data)])
    assert response.status_code in (200, 302), response.status_code
    files = client.get("/api/files").get_json()["files"]
    match = [row for row in files if row["name"] == name]
    assert match, files
    return match[0]["id"]
