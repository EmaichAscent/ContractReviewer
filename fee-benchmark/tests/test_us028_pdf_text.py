"""CLI-US-028: Read text from text-based PDFs."""
import io
import logging

import pdfplumber
from sqlalchemy import text

from conftest import post_files
from madeup_docs import MadeUpDocs
from readhelp import drain, file_row, pages, store


def test_tc_028_1_twelve_page_pdf_saves_pages_1_to_12(admin_client, app, owner_engine):
    blob = MadeUpDocs.text_pdf(12)
    file_id = store(admin_client, "twelve.pdf", blob)
    drain(app)
    saved = pages(owner_engine, file_id)
    assert [row["page_number"] for row in saved] == list(range(1, 13))
    with pdfplumber.open(io.BytesIO(blob)) as pdf:
        expected = pdf.pages[4].extract_text() or ""
    assert "5 of 12" in saved[4]["body"]
    assert "5 of 12" in expected


def test_tc_028_2_mixed_pdf_marks_text_and_needs_ocr(admin_client, app, owner_engine):
    file_id = store(admin_client, "mixed.pdf", MadeUpDocs.mixed_pdf())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert [row["page_kind"] for row in saved[:3]] == ["Has text", "Has text", "Has text"]
    assert [row["page_kind"] for row in saved[3:]] == ["Needs OCR", "Needs OCR"]
    assert all(row["ocr_applied"] for row in saved[3:])


def test_tc_028_3_hundred_page_text_pdf_finishes_within_60_seconds(admin_client, app, owner_engine):
    import time

    file_id = store(admin_client, "hundred.pdf", MadeUpDocs.text_pdf(100))
    started = time.monotonic()
    drain(app)
    assert time.monotonic() - started < 60
    assert file_row(owner_engine, file_id)["processing_status"] == "Read"
    assert len(pages(owner_engine, file_id)) == 100


def test_tc_028_4_password_protected_pdf_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "locked.pdf", MadeUpDocs.password_pdf())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["failure_reason"] == "Password protected"


def test_tc_028_5_batch_with_one_damaged_pdf_and_two_good_files(admin_client, app, owner_engine):
    post_files(admin_client, [
        ("damaged.pdf", MadeUpDocs.corrupt_pdf()),
        ("good-one.pdf", MadeUpDocs.text_pdf(1, "Good one")),
        ("good-two.pdf", MadeUpDocs.text_pdf(1, "Good two")),
    ])
    drain(app)
    with owner_engine.connect() as conn:
        rows = {r["original_name"]: dict(r) for r in conn.execute(text(
            "SELECT original_name, processing_status, failure_reason FROM stored_files")).mappings()}
    assert rows["damaged.pdf"]["processing_status"] == "Failed"
    assert rows["damaged.pdf"]["failure_reason"] == "Corrupt file"
    assert rows["good-one.pdf"]["processing_status"] == "Read"
    assert rows["good-two.pdf"]["processing_status"] == "Read"


def test_tc_028_6_logs_and_audit_contain_no_document_text(admin_client, app, owner_engine, caplog):
    marker = "UNIQUEMADEUPDOCUMENTTEXT999"
    blob = MadeUpDocs.text_pdf(1, marker)
    with caplog.at_level(logging.DEBUG):
        file_id = store(admin_client, "secret-text.pdf", blob)
        drain(app)
    assert marker not in caplog.text
    bad = b"%PDF-1.4\nUNIQUEBADHEADERBYTES"
    with caplog.at_level(logging.DEBUG):
        bad_id = store(admin_client, "bad-header.pdf", bad)
        drain(app)
    assert "UNIQUEBADHEADERBYTES" not in caplog.text
    assert file_row(owner_engine, bad_id)["processing_status"] == "Failed"
    with owner_engine.connect() as conn:
        dump = " ".join(str(v) for row in conn.execute(text("SELECT * FROM audit_log")) for v in row)
        body = conn.execute(text("SELECT body FROM file_pages WHERE file_id=:id"), {"id": file_id}).scalar()
    assert marker in (body or "")
    assert marker not in dump


def test_tc_028_7_unauthenticated_page_text_returns_401(admin_client, app, owner_engine):
    file_id = store(admin_client, "auth-text.pdf", MadeUpDocs.text_pdf(1))
    drain(app)
    anon = app.test_client()
    assert anon.get(f"/files/{file_id}/text").status_code == 401
    assert anon.get(f"/files/{file_id}/pages/1").status_code == 401
    assert admin_client.get(f"/files/{file_id}/text").status_code == 200
