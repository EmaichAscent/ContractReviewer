"""Helpers for Release 1B extraction tests."""
from readhelp import drain, file_row, store


def extract_agreement(client, app, name, data):
    file_id = store(client, name, data)
    drain(app)
    response = client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    assert response.status_code in (200, 302), response.status_code
    drain(app)
    return file_id


def fees_for(owner_engine, file_id):
    from sqlalchemy import text

    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(text(
            """SELECT * FROM fees WHERE source_file_id=:id AND replaced_at IS NULL ORDER BY id"""),
            {"id": file_id})]
