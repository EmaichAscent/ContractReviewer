"""CLI-US-033: Find fees in tables in PDF, Word and Excel."""
import logging

from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from madeup_docs import MadeUpDocs
from madeup_fees import TABLE_ANSWER_KEY, TABLE_ROWS, MadeUpFees
from readhelp import drain, file_row, store


def test_tc_033_1_ten_row_table_creates_ten_proposed_fees(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "ten-rows.pdf", MadeUpFees.pdf_table(TABLE_ROWS[:10]))
    found = fees_for(owner_engine, file_id)
    table_fees = [row for row in found if row["source_text"]]
    assert len(table_fees) >= 10
    for row in table_fees[:10]:
        assert row["state"] == "Proposed"
        assert row["source_text"]
        assert row["source_page"] == 1


def test_tc_033_2_table_across_pages_keeps_each_page_number(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "two-page-table.pdf", MadeUpFees.pdf_table_two_pages())
    found = fees_for(owner_engine, file_id)
    pages = {row["source_page"] for row in found if row["source_page"]}
    assert 6 in pages
    assert 7 in pages


def test_tc_033_3_xlsx_row_shows_sheet_and_cell_range(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "fees.xlsx", MadeUpFees.xlsx_fees())
    found = fees_for(owner_engine, file_id)
    assert any(row["source_cell_range"] == "Fees!A4:D4" for row in found)


def test_tc_033_4_group_heading_is_kept_as_a_note(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "grouped.pdf", MadeUpFees.pdf_two_group_headings())
    found = fees_for(owner_engine, file_id)
    office = [row for row in found if "Certified mailings" in row["name_as_written"] or "Scans" in row["name_as_written"]]
    extra = [row for row in found if "Meeting minutes" in row["name_as_written"] or "After-hours" in row["name_as_written"]]
    assert office and extra
    assert all("Office services" in (row["notes"] or "") for row in office)
    assert all("Additional services" in (row["notes"] or "") for row in extra)


def test_tc_033_5_unit_and_amount_columns_are_combined(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "columns.pdf", MadeUpFees.pdf_unit_amount_columns())
    found = fees_for(owner_engine, file_id)
    match = [row for row in found if "Certified mailings" in row["name_as_written"]]
    assert match
    assert float(match[0]["amount"]) == 12.50
    with owner_engine.connect() as conn:
        unit = conn.execute(text("SELECT name FROM unit_bases WHERE id=:id"),
                            {"id": match[0]["unit_basis_id"]}).scalar()
    assert unit == "Per letter"
    assert match[0]["confidence_label"] in ("High", "Medium")


def test_tc_033_6_second_extraction_does_not_duplicate_fees(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "twice.pdf", MadeUpFees.pdf_table())
    first = len(fees_for(owner_engine, file_id))
    from feebench.processing import Processing
    with app.extensions["feebench_engine"].begin() as conn:
        Processing.extract_file(conn, file_id)
    assert len(fees_for(owner_engine, file_id)) == first


def test_tc_033_7_non_fee_table_creates_only_proposed_fees(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "roster.pdf", MadeUpFees.pdf_non_fee_table())
    found = fees_for(owner_engine, file_id)
    assert all(row["state"] == "Proposed" for row in found)
    assert all(row["state"] not in ("Approved", "Auto-accepted") for row in found)


def test_tc_033_8_five_fixtures_find_at_least_90_percent_of_marked_rows(admin_client, app, owner_engine):
    fixtures = {
        "table-a.pdf": MadeUpFees.pdf_table(TABLE_ROWS[:12]),
        "table-b.pdf": MadeUpFees.pdf_table(TABLE_ROWS[:12], "Second made-up fee schedule"),
        "table-c.docx": MadeUpFees.docx_table(TABLE_ROWS[:12]),
        "table-d.docx": MadeUpFees.docx_table(TABLE_ROWS[:12], "Second made-up Word fee table."),
        "table-e.xlsx": MadeUpFees.xlsx_fees(),
    }
    # xlsx fixture currently holds one data row; expand it for the 60-row key.
    from openpyxl import Workbook
    import io
    book = Workbook()
    sheet = book.active
    sheet.title = "Fees"
    sheet["A1"] = "Fee"
    sheet["B1"] = "Amount"
    sheet["C1"] = "Unit"
    for index, row in enumerate(TABLE_ROWS[:12], start=2):
        sheet.cell(index, 1).value = row[0]
        sheet.cell(index, 2).value = row[1]
        sheet.cell(index, 3).value = row[2]
    buf = io.BytesIO()
    book.save(buf)
    fixtures["table-e.xlsx"] = buf.getvalue()
    marked = 0
    hits = 0
    for name, data in fixtures.items():
        expected = TABLE_ANSWER_KEY[name]
        marked += len(expected)
        file_id = extract_agreement(admin_client, app, name, data)
        names = " ".join(row["name_as_written"] for row in fees_for(owner_engine, file_id)).casefold()
        hits += sum(1 for item in expected if item.casefold() in names)
    assert marked == 60
    assert hits >= 54


def test_tc_033_9_template_file_is_not_extracted(admin_client, app, owner_engine):
    file_id = store(admin_client, "template-fees.pdf", MadeUpFees.pdf_table())
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "template"})
    drain(app)
    assert file_row(owner_engine, file_id)["processing_status"] == "Not applicable"
    assert fees_for(owner_engine, file_id) == []


def test_tc_033_10_attached_xlsx_companion_list_creates_proposed_fees(admin_client, app, owner_engine):
    main_id = extract_agreement(admin_client, app, "main-agree.pdf", MadeUpFees.pdf_sentences(
        ["Management Agreement", "Signature: sample", "Enough letters for the made-up agreement page."]))
    companion = store(admin_client, "companion.xlsx", MadeUpFees.xlsx_fees())
    drain(app)
    admin_client.post(f"/files/{companion}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{companion}/attach", data={"main_id": str(main_id), "role": "fee_schedule"})
    drain(app)
    from feebench.processing import Processing
    with app.extensions["feebench_engine"].begin() as conn:
        Processing.extract_file(conn, companion)
    found = fees_for(owner_engine, companion)
    assert found
    assert all(row["state"] == "Proposed" for row in found)
    assert any(row["source_cell_range"] and row["source_cell_range"].startswith("Fees!") for row in found)


def test_tc_033_11_logs_and_audit_contain_no_fee_text(admin_client, app, owner_engine, caplog):
    marker_name = "UniqueMadeUpFeeName999"
    rows = [(marker_name, "$19.99", "Per letter")] + list(TABLE_ROWS[:9])
    with caplog.at_level(logging.DEBUG):
        file_id = extract_agreement(admin_client, app, "secret-fees.pdf", MadeUpFees.pdf_table(rows))
    assert marker_name not in caplog.text
    assert "19.99" not in caplog.text
    with owner_engine.connect() as conn:
        dump = " ".join(str(v) for row in conn.execute(text("SELECT * FROM audit_log")) for v in row)
    assert marker_name not in dump
    assert "19.99" not in dump
    assert fees_for(owner_engine, file_id)


def test_tc_033_1_word_table_on_page_two_keeps_page_two(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "word-page-two.docx", MadeUpFees.docx_table_page_two())
    found = [row for row in fees_for(owner_engine, file_id) if "Certified mailings" in row["name_as_written"]]
    assert found
    assert found[0]["source_page"] == 2
    with owner_engine.connect() as conn:
        pages = [r[0] for r in conn.execute(text(
            "SELECT page_number FROM file_tables WHERE file_id=:id"), {"id": file_id})]
    assert 2 in pages


def test_service_fee_unit_header_uses_fee_as_amount(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "service-fee-unit.pdf", MadeUpFees.pdf_service_fee_unit())
    match = [row for row in fees_for(owner_engine, file_id) if "Certified mailings" in row["name_as_written"]]
    assert match
    assert float(match[0]["amount"]) == 12.50
    with owner_engine.connect() as conn:
        unit = conn.execute(text("SELECT name FROM unit_bases WHERE id=:id"),
                            {"id": match[0]["unit_basis_id"]}).scalar()
    assert unit == "Per letter"


def test_numeric_spreadsheet_amount_without_unit_is_kept(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "numeric.xlsx", MadeUpFees.xlsx_numeric_amount())
    match = [row for row in fees_for(owner_engine, file_id) if "numeric levy" in row["name_as_written"].casefold()]
    assert match
    assert float(match[0]["amount"]) == 1200
    assert match[0]["needs_unit_basis"] is True


def test_tc_033_12_signed_out_fee_address_returns_401(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "auth-fees.pdf", MadeUpFees.pdf_table())
    anon = app.test_client()
    assert anon.get(f"/files/{file_id}/fees").status_code == 401
    assert admin_client.get(f"/files/{file_id}/fees").status_code == 200
