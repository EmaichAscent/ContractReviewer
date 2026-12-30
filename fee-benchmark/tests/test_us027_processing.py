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


def test_tc_027_2_extracted_status_shows_fee_count(admin_client, app, owner_engine):
    from extracthelp import extract_agreement, fees_for
    from madeup_fees import MadeUpFees

    file_id = extract_agreement(admin_client, app, "made-up-extract.pdf", MadeUpFees.pdf_table())
    row = file_row(owner_engine, file_id)
    found = fees_for(owner_engine, file_id)
    assert row["processing_status"] == "Extracted"
    assert row["fee_count"] == len(found)
    assert found
    page = admin_client.get(f"/files/{file_id}")
    assert b"Extracted" in page.data
    assert str(row["fee_count"]).encode() in page.data
    assert b"fees found" in page.data.lower() or b"Fees found" in page.data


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


def test_tc_027_7_reextraction_replaces_only_unedited_proposed_fees(admin_client, app, owner_engine):
    from extracthelp import extract_agreement, fees_for
    from madeup_fees import MadeUpFees
    from sqlalchemy import text

    file_id = extract_agreement(admin_client, app, "made-up-reextract.pdf", MadeUpFees.pdf_table())
    current = fees_for(owner_engine, file_id)
    assert len(current) >= 3
    proposed_id = current[0]["id"]
    approved = current[1]["id"]
    rejected = current[2]["id"]
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per month'")).scalar()
    admin_client.post(f"/fees/{approved}", data={
        "name_as_written": current[1]["name_as_written"], "amount_kind": "Dollar amount",
        "amount": str(current[1]["amount"]), "unit_basis_id": str(current[1]["unit_basis_id"] or unit_id),
        "fee_type_id": str(current[1]["fee_type_id"] or type_id),
        "source_file_id": str(file_id), "source_page": str(current[1]["source_page"] or ""),
    })
    approved_response = admin_client.post(f"/fees/{approved}/state", data={"state": "Approved"})
    assert approved_response.status_code in (200, 302), approved_response.data[:300]
    rejected_response = admin_client.post(f"/fees/{rejected}/state", data={"state": "Rejected"})
    assert rejected_response.status_code in (200, 302), rejected_response.data[:300]
    with owner_engine.connect() as conn:
        states = {row["id"]: row["state"] for row in conn.execute(text(
            "SELECT id, state FROM fees WHERE id IN (:a, :b)"), {"a": approved, "b": rejected}).mappings()}
    assert states[approved] == "Approved"
    assert states[rejected] == "Rejected"
    with owner_engine.begin() as conn:
        edited = conn.execute(text("""INSERT INTO fees
            (name_as_written, amount_kind, amount, amount_text, source_file_id, source_text,
             as_read_snapshot, state, origin, staff_edited)
            VALUES ('Made-up edited fee', 'Dollar amount', 13, '', :f, 'edited',
                    '{"state":"Proposed"}'::jsonb, 'Proposed', 'extracted', true) RETURNING id"""),
            {"f": file_id}).scalar()
        staff = conn.execute(text("""INSERT INTO fees
            (name_as_written, amount_kind, amount, amount_text, source_file_id, source_text,
             as_read_snapshot, state, origin, staff_edited)
            VALUES ('Made-up staff fee', 'Dollar amount', 14, '', :f, 'staff',
                    '{"state":"Proposed"}'::jsonb, 'Proposed', 'staff', false) RETURNING id"""),
            {"f": file_id}).scalar()
    with owner_engine.connect() as conn:
        before = {row["id"]: dict(row) for row in conn.execute(text(
            "SELECT id, name_as_written, amount, state, staff_edited, origin FROM fees WHERE id IN (:a,:b,:c,:d)"),
            {"a": approved, "b": rejected, "c": edited, "d": staff}).mappings()}
    from feebench.processing import Processing
    with app.app_context():
        with app.extensions["feebench_engine"].begin() as conn:
            Processing.extract_file(conn, file_id)
    with owner_engine.connect() as conn:
        after = {row["id"]: dict(row) for row in conn.execute(text(
            "SELECT id, name_as_written, amount, state, staff_edited, origin, replaced_at FROM fees WHERE id IN (:a,:b,:c,:d,:p)"),
            {"a": approved, "b": rejected, "c": edited, "d": staff, "p": proposed_id}).mappings()}
    for fee_id in (approved, rejected, edited, staff):
        assert after[fee_id]["name_as_written"] == before[fee_id]["name_as_written"]
        assert after[fee_id]["amount"] == before[fee_id]["amount"]
        assert after[fee_id]["state"] == before[fee_id]["state"]
        assert after[fee_id]["replaced_at"] is None
    assert after[proposed_id]["replaced_at"] is not None
    extracted = [row for row in fees_for(owner_engine, file_id) if row["origin"] == "extracted" and row["name_as_written"] == current[0]["name_as_written"]]
    assert extracted
    target = extracted[0]
    edited = admin_client.post(f"/fees/{target['id']}", data={
        "name_as_written": target["name_as_written"], "amount_kind": "Dollar amount",
        "amount": "99.00", "unit_basis_id": str(target["unit_basis_id"] or ""),
        "fee_type_id": str(target["fee_type_id"] or ""),
        "source_file_id": str(file_id), "source_page": str(target["source_page"] or ""),
    })
    assert edited.status_code in (200, 302), edited.data[:300]
    before_count = len(fees_for(owner_engine, file_id))
    with app.app_context():
        with app.extensions["feebench_engine"].begin() as conn:
            Processing.extract_file(conn, file_id)
    after_fees = fees_for(owner_engine, file_id)
    assert len(after_fees) == before_count
    edited_row = [row for row in after_fees if row["id"] == target["id"]][0]
    assert float(edited_row["amount"]) == 99.00

    tier_file = extract_agreement(admin_client, app, "made-up-tier-edit.pdf", MadeUpFees.pdf_tiers([
        "$1,000 to $2,000: 10%",
        "$2,000 and over: 8%",
    ]))
    tier_fee = [row for row in fees_for(owner_engine, tier_file) if row["amount"] is None][0]
    changed = admin_client.post(f"/fees/{tier_fee['id']}", data={
        "name_as_written": tier_fee["name_as_written"], "amount_kind": "Dollar amount",
        "amount": "40.00", "unit_basis_id": str(tier_fee["unit_basis_id"] or ""),
        "fee_type_id": str(tier_fee["fee_type_id"] or ""),
        "source_file_id": str(tier_file), "source_page": str(tier_fee["source_page"] or ""),
    })
    assert changed.status_code in (200, 302), changed.data[:300]
    before_tier = len(fees_for(owner_engine, tier_file))
    with app.app_context():
        with app.extensions["feebench_engine"].begin() as conn:
            Processing.extract_file(conn, tier_file)
    assert len(fees_for(owner_engine, tier_file)) == before_tier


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
