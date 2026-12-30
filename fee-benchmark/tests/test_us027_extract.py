"""CLI-US-027 deferred and new extraction checks."""
from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


def test_tc_027_14_zero_fees_still_shows_extracted(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "no-fees.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up agreement with no fee lines.",
         "The board meets on the first Tuesday of each sample month."]))
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Extracted"
    assert row["fee_count"] == 0
    page = admin_client.get(f"/files/{file_id}")
    assert b"Extracted" in page.data
    assert b"Fees found" in page.data
    assert b"(0)" in page.data
    assert fees_for(owner_engine, file_id) == []


def test_tc_027_15_already_read_agreements_are_extracted_automatically(admin_client, app, owner_engine, test_db, tmp_path):
    agree = store(admin_client, "already-agree.pdf", MadeUpFees.pdf_table())
    other = store(admin_client, "already-template.pdf", MadeUpFees.pdf_table())
    drain(app)
    admin_client.post(f"/files/{agree}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{other}/classification", data={"classification": "template"})
    with owner_engine.begin() as conn:
        conn.execute(text("""UPDATE stored_files SET processing_status='Read', fee_count=0
                             WHERE id=:id"""), {"id": agree})
        conn.execute(text("UPDATE fees SET replaced_at=now() WHERE source_file_id=:id"), {"id": agree})
        before = conn.execute(text("SELECT count(*) FROM stored_files")).scalar()
    from conftest import build_app
    started = build_app(test_db[0], "test", tmp_path / "extract-start", EXTRACT_EXISTING_ON_START=True)
    try:
        first = {"files_processed": file_row(owner_engine, agree)["processing_status"] == "Extracted"}
    finally:
        started.extensions["feebench_engine"].dispose()
    from feebench.processing import ExtractExisting
    second = ExtractExisting.run(app)
    row = file_row(owner_engine, agree)
    assert row["processing_status"] == "Extracted"
    assert row["fee_count"] == len(fees_for(owner_engine, agree))
    assert file_row(owner_engine, other)["processing_status"] == "Not applicable"
    assert fees_for(owner_engine, other) == []
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM stored_files")).scalar() == before
        actions = [r[0] for r in conn.execute(text("SELECT action FROM audit_log"))]
    assert "file.extract_existing" in actions
    assert first["files_processed"] >= 1
    assert second["files_processed"] == 0
