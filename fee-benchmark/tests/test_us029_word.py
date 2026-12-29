"""CLI-US-029: Read .docx and .doc files."""
from sqlalchemy import text

from madeup_docs import MadeUpDocs
from readhelp import drain, file_row, pages, store


def _tables(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT * FROM file_tables WHERE file_id=:id ORDER BY table_index"), {"id": file_id})]


def test_tc_029_1_docx_table_keeps_4_rows_and_3_columns(admin_client, app, owner_engine):
    file_id = store(admin_client, "table.docx", MadeUpDocs.docx_table())
    drain(app)
    tables = _tables(owner_engine, file_id)
    assert tables
    grid = tables[0]["grid"]
    assert len(grid) == 4 and all(len(row) == 3 for row in grid)
    assert grid[0] == ["Fee", "Amount", "Unit"]
    assert grid[1][0] == "Management fee"


def test_tc_029_2_docx_pdf_copy_exists_and_page_numbers_match(admin_client, app, owner_engine):
    file_id = store(admin_client, "pages.docx", MadeUpDocs.docx_plain())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["pdf_copy_key"]
    path = admin_client.application.extensions["feebench_storage"] / "objects" / row["pdf_copy_key"]
    assert path.exists() and path.read_bytes().startswith(b"%PDF")
    saved = pages(owner_engine, file_id)
    assert saved and saved[0]["page_number"] == 1


def test_tc_029_3_legacy_doc_matches_docx_text_and_table(admin_client, app, owner_engine):
    docx = MadeUpDocs.office_from_html("docx")
    doc_bytes = MadeUpDocs.office_from_html("doc")
    docx_id = store(admin_client, "table.docx", docx)
    drain(app)
    doc_id = store(admin_client, "table.doc", doc_bytes)
    drain(app)
    assert _tables(owner_engine, docx_id)[0]["grid"] == _tables(owner_engine, doc_id)[0]["grid"]
    assert pages(owner_engine, docx_id)[0]["body"]
    assert pages(owner_engine, doc_id)[0]["body"]


def test_tc_029_4_tracked_changes_are_read_without_deleted_text(admin_client, app, owner_engine):
    file_id = store(admin_client, "tracked.docx", MadeUpDocs.docx_tracked())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read"
    assert row["contains_tracked_changes"] is True
    body = " ".join(page["body"] for page in pages(owner_engine, file_id))
    assert "Inserted made-up fee line" in body
    assert "Deleted made-up fee line" not in body
    assert b"Contains tracked changes" in admin_client.get(f"/files/{file_id}").data


def test_tc_029_5_password_protected_docx_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "locked.docx", MadeUpDocs.encrypted_office())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["failure_reason"] == "Password protected"


def test_tc_029_6_corrupt_doc_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "broken.doc", MadeUpDocs.corrupt_doc())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["failure_reason"] == "Corrupt file"


def test_three_page_docx_keeps_each_page_and_the_page_one_table(admin_client, app, owner_engine):
    file_id = store(admin_client, "three.docx", MadeUpDocs.docx_three_pages())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert [row["page_number"] for row in saved] == [1, 2, 3]
    assert "page one heading" in saved[0]["body"]
    assert "Scan fee" in saved[0]["body"]
    assert "ALPHA-TWO" not in saved[0]["body"]
    assert "ALPHA-THREE" not in saved[0]["body"]
    assert "ALPHA-TWO" in saved[1]["body"]
    assert "ALPHA-THREE" not in saved[1]["body"]
    assert "ALPHA-THREE" in saved[2]["body"]
    assert "page one heading" not in saved[2]["body"]


def test_two_page_docx_drops_a_deletion_on_page_two(admin_client, app, owner_engine):
    file_id = store(admin_client, "tracked-two.docx", MadeUpDocs.docx_tracked_two_pages())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read"
    assert row["contains_tracked_changes"] is True
    saved = pages(owner_engine, file_id)
    assert len(saved) == 2
    joined = " ".join(page["body"] for page in saved)
    assert "Second page accepted made-up fee line" in saved[1]["body"]
    assert "Deleted page two made-up fee line" not in joined
    assert b"Contains tracked changes" in admin_client.get(f"/files/{file_id}").data


def test_tc_029_7_signed_in_users_can_open_word_text_and_anonymous_gets_401(admin_client, reviewer_client, app):
    file_id = store(admin_client, "open.docx", MadeUpDocs.docx_plain())
    drain(app)
    assert admin_client.get(f"/files/{file_id}/text").status_code == 200
    assert reviewer_client.get(f"/files/{file_id}/text").status_code == 200
    assert app.test_client().get(f"/files/{file_id}/text").status_code == 401
