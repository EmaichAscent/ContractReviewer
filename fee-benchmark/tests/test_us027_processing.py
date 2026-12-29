"""CLI-US-027: Processing status, retry, and Read existing files.

TC-027-2 and TC-027-7 are deferred to Release 1B.
"""
import pytest
from sqlalchemy import text

from conftest import audit_rows, post_files
from madeup_docs import MadeUpDocs
from readhelp import drain, events, file_row, store


def test_tc_027_1_uploading_a_text_pdf_moves_uploaded_to_reading_to_read(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-text.pdf", MadeUpDocs.text_pdf(1))
    assert file_row(owner_engine, file_id)["processing_status"] == "Uploaded"
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read"
    assert events(owner_engine, file_id)[:3] == ["Uploaded", "Reading", "Read"]
    page = admin_client.get("/library")
    assert b"Read" in page.data
    assert b"Read" in admin_client.get(f"/files/{file_id}").data


@pytest.mark.skip(reason="Deferred to Release 1B")
def test_tc_027_2_deferred_to_release_1b():
    """Fee extraction after Read is Release 1B."""


def test_tc_027_3_template_file_shows_not_applicable_and_no_fees(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-template.pdf", MadeUpDocs.text_pdf(1, "Template page"))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "template"})
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Not applicable"
    assert row["fee_count"] == 0
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM fees")).scalar() == 0
    assert b"Not applicable" in admin_client.get(f"/files/{file_id}").data


def test_tc_027_4_password_protected_pdf_fails_with_password_protected(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-locked.pdf", MadeUpDocs.password_pdf())
    drain(app)
    # Permanent failures still retry on the controlled clock; finish the retries.
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["failure_reason"] == "Password protected"
    assert b"Failed: Password protected" in admin_client.get(f"/files/{file_id}").data


def test_tc_027_5_failing_step_retries_three_times_two_minutes_apart(admin_client, app, owner_engine, clock, caplog):
    import logging
    caplog.set_level(logging.INFO)
    file_id = store(admin_client, "made-up-corrupt.pdf", MadeUpDocs.corrupt_pdf())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["retry_count"] == 1
    assert f"file {file_id} retry 1/3 scheduled" in caplog.text
    assert "made-up-corrupt" not in caplog.text
    for expected in (2, 3):
        clock.advance(minutes=2)
        drain(app)
        row = file_row(owner_engine, file_id)
        assert row["retry_count"] == expected
        assert row["processing_status"] == "Failed"
    clock.advance(minutes=2)
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["next_retry_at"] is None
    clock.advance(minutes=10)
    drain(app)
    assert file_row(owner_engine, file_id)["processing_status"] == "Failed"


def test_tc_027_6_retry_restarts_from_reading_and_writes_an_audit_entry(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-corrupt.pdf", MadeUpDocs.corrupt_pdf())
    drain(app)
    assert admin_client.post(f"/files/{file_id}/retry").status_code == 302
    assert file_row(owner_engine, file_id)["processing_status"] == "Reading"
    assert audit_rows(owner_engine, "file.retry")[-1]["object_id"] == str(file_id)
    drain(app)


@pytest.mark.skip(reason="Deferred to Release 1B")
def test_tc_027_7_deferred_to_release_1b():
    """Failure reporting for extraction is Release 1B."""


def test_tc_027_8_step_over_ten_minutes_fails_timed_out(admin_client, app, owner_engine, clock):
    def slow(_file_id):
        clock.advance(minutes=11)

    app.config["READ_STEP_HOOK"] = slow
    file_id = store(admin_client, "made-up-slow.pdf", MadeUpDocs.text_pdf(1))
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["failure_reason"] == "Timed out"


def test_tc_027_9_reviewer_and_admin_can_retry(admin_client, reviewer_client, app, owner_engine):
    file_id = store(admin_client, "made-up-corrupt.pdf", MadeUpDocs.corrupt_pdf())
    drain(app)
    assert reviewer_client.post(f"/files/{file_id}/retry").status_code == 302
    drain(app)
    assert admin_client.post(f"/files/{file_id}/retry").status_code == 302


def test_tc_027_10_read_existing_files_queues_pre_1a_uploaded_rows(admin_client, app, owner_engine, admin):
    blob = MadeUpDocs.text_pdf(1, "Existing page")
    file_id = store(admin_client, "pre-1a.pdf", blob)
    with owner_engine.begin() as conn:
        conn.execute(text("""UPDATE stored_files
                               SET processing_status='Uploaded', read_queued=false, failure_reason=NULL
                             WHERE id=:id"""), {"id": file_id})
        before = conn.execute(text("SELECT count(*) FROM stored_files")).scalar()
    page = admin_client.get("/library")
    assert b"Read existing files" in page.data
    response = admin_client.post("/library/read-existing")
    assert response.status_code == 200
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] in ("Read", "Failed")
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM stored_files")).scalar() == before
    assert audit_rows(owner_engine, "file.read_existing")


def test_tc_027_11_only_uploaded_files_are_queued(admin_client, app, owner_engine):
    read_id = store(admin_client, "already-read.pdf", MadeUpDocs.text_pdf(1, "Already read"))
    drain(app)
    failed_id = store(admin_client, "already-failed.pdf", MadeUpDocs.corrupt_pdf())
    drain(app)
    waiting_id = store(admin_client, "still-uploaded.pdf", MadeUpDocs.text_pdf(1, "Waiting"))
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE stored_files SET read_queued=false WHERE id=:id"), {"id": waiting_id})
        conn.execute(text("UPDATE stored_files SET next_retry_at=NULL WHERE id=:id"), {"id": failed_id})
    admin_client.post("/library/read-existing")
    drain(app)
    assert file_row(owner_engine, read_id)["processing_status"] == "Read"
    assert file_row(owner_engine, failed_id)["processing_status"] == "Failed"
    assert file_row(owner_engine, waiting_id)["processing_status"] == "Read"


def test_tc_027_12_zero_uploaded_files_says_nothing_is_waiting(admin_client):
    page = admin_client.get("/library")
    assert b"There are no files waiting to be read." in page.data
    response = admin_client.post("/library/read-existing")
    assert b"There are no files waiting to be read." in response.data


def test_tc_027_13_reviewer_cannot_read_existing_files(reviewer_client, admin_client, owner_engine):
    store(admin_client, "waiting.pdf", MadeUpDocs.text_pdf(1))
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE stored_files SET read_queued=false, processing_status='Uploaded'"))
    page = reviewer_client.get("/library")
    assert b"Read existing files" not in page.data
    assert reviewer_client.post("/library/read-existing").status_code == 403
    with owner_engine.connect() as conn:
        queued = conn.execute(text("SELECT read_queued FROM stored_files")).scalar()
    assert queued is False
