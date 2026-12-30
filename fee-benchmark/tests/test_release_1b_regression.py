"""Release 1B regression checks."""
import logging
import socket

from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from feebench import access
from madeup_docs import MadeUpDocs
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, pages, store


def test_tc_004_6_every_new_1b_route_declares_a_role(app):
    table = access.role_table(app)
    assert access.undeclared_routes(app) == []
    needed = (
        "/files/<int:file_id>/fees",
        "/admin/fees/rematch",
        "/files/<int:file_id>/duplicate/not",
        "/files/<int:file_id>/duplicate/exclude",
        "/files/<int:file_id>/duplicate/undo",
        "/files/<int:file_id>/suggestion/classification",
        "/files/<int:file_id>/suggestion/date",
        "/files/<int:file_id>/suggestion/date/ignore",
    )
    rules = {rule.rule: table[rule.endpoint] for rule in app.url_map.iter_rules()}
    for path in needed:
        assert path in rules
        assert rules[path] in access.ROLES


def test_tc_027_3_template_stays_not_applicable_with_no_fees(admin_client, app, owner_engine):
    file_id = store(admin_client, "reg-template.pdf", MadeUpFees.pdf_table())
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "template"})
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Not applicable"
    assert fees_for(owner_engine, file_id) == []


def test_tc_028_6_extraction_logs_contain_no_document_text(admin_client, app, owner_engine, caplog):
    marker = "UNIQUEMADEUPEXTRACTTEXT999"
    with caplog.at_level(logging.DEBUG):
        file_id = extract_agreement(admin_client, app, "reg-secret.pdf", MadeUpFees.pdf_sentences(
            [marker, "Reminder letters are billed at $25 per letter."]))
    assert marker not in caplog.text
    with owner_engine.connect() as conn:
        dump = " ".join(str(v) for row in conn.execute(text("SELECT * FROM audit_log")) for v in row)
    assert marker not in dump
    assert fees_for(owner_engine, file_id)


def test_tc_029_4_tracked_changes_keep_inserted_fees_only(admin_client, app, owner_engine):
    file_id = store(admin_client, "tracked-fees.docx", MadeUpFees.docx_tracked_fees())
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Contains tracked changes" in page.data
    body = " ".join(row["body"] for row in pages(owner_engine, file_id))
    assert "Deleted made-up fee line" not in body
    found = fees_for(owner_engine, file_id)
    assert found
    blob = " ".join(row["source_text"] for row in found)
    assert "25" in blob
    assert "Deleted made-up fee line" not in blob
    assert all(float(row["amount"]) != 99 for row in found if row["amount"] is not None)


def test_tc_031_7_extraction_and_ocr_make_no_outside_calls(admin_client, app, owner_engine, monkeypatch):
    real_connect = socket.socket.connect

    def guarded(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("network call during extraction or OCR")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    extract_agreement(admin_client, app, "reg-ocr.pdf", MadeUpDocs.image_pdf(1, "Local OCR page"))
    extract_agreement(admin_client, app, "reg-table.pdf", MadeUpFees.pdf_table())


def test_reg_1b_1_approved_fee_cannot_clear_type_or_unit(admin_client, owner_engine):
    with owner_engine.connect() as conn:
        type_id = conn.execute(text("SELECT id FROM fee_types WHERE name='Management fee'")).scalar()
        unit_id = conn.execute(text("SELECT id FROM unit_bases WHERE name='Per month'")).scalar()
    admin_client.post("/fees", data={"name_as_written": "Made-up management fee", "amount_kind": "Dollar amount",
                                     "amount": "100", "fee_type_id": str(type_id), "unit_basis_id": str(unit_id)})
    admin_client.post("/fees/1/state", data={"state": "Approved"})
    cleared_type = admin_client.post("/fees/1", data={
        "name_as_written": "Made-up management fee", "amount_kind": "Dollar amount", "amount": "100",
        "unit_basis_id": str(unit_id)})
    assert cleared_type.status_code == 400 and b"Pick a fee type first" in cleared_type.data
    cleared_unit = admin_client.post("/fees/1", data={
        "name_as_written": "Made-up management fee", "amount_kind": "Dollar amount", "amount": "100",
        "fee_type_id": str(type_id)})
    assert cleared_unit.status_code == 400 and b"Pick a unit basis" in cleared_unit.data


def test_reg_1b_2_auto_accepted_is_refused(admin_client, owner_engine):
    admin_client.post("/fees", data={"name_as_written": "Made-up proposed fee", "amount_kind": "Dollar amount",
                                     "amount": "10"})
    response = admin_client.post("/fees/1/state", data={"state": "Auto-accepted"})
    assert response.status_code == 400
    assert b"Auto-accepted is not available" in response.data
    with owner_engine.connect() as conn:
        assert conn.execute(text("SELECT state FROM fees WHERE id=1")).scalar() == "Proposed"


def test_reg_1b_3_catalog_counts_after_1b_migration(owner_engine):
    with owner_engine.connect() as conn:
        units = conn.execute(text("SELECT count(*) FROM unit_bases")).scalar()
        types = conn.execute(text("SELECT count(*) FROM fee_types")).scalar()
        groups = conn.execute(text("SELECT count(*) FROM fee_groups")).scalar()
    assert units == 28
    assert types == 71
    assert groups == 8


def test_reg_1b_4_extraction_never_approves_or_auto_accepts(admin_client, app, owner_engine):
    extract_agreement(admin_client, app, "reg-states.pdf", MadeUpFees.pdf_table())
    extract_agreement(admin_client, app, "reg-sent.pdf", MadeUpFees.pdf_sentences(
        ["Reminder letters are billed at $25 per letter."]))
    with owner_engine.connect() as conn:
        states = [r[0] for r in conn.execute(text("SELECT state FROM fees WHERE replaced_at IS NULL"))]
    assert states
    assert all(state == "Proposed" for state in states)
