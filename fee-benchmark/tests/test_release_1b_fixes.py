"""Review-fix checks for Release 1B."""
import logging

from sqlalchemy import text

from extracthelp import extract_agreement, fees_for
from feebench.amounts import AmountRules
from feebench.suggest import ClassificationSuggest, DateSuggest
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


def _client(client, file_id, name):
    return client.post(f"/files/{file_id}/client", data={
        "new_name": name, "new_city": "Sampleville", "new_state": "TX"})


def test_bare_number_and_year_range_are_not_fees():
    days = AmountRules.parse("within 15 days")
    assert days["amount"] is None
    assert days["amount_kind"] == "Other (text)"
    yearly = AmountRules.parse("12 per year")
    assert yearly["amount"] is None
    comma = AmountRules.parse("1,200")
    assert comma["amount"] is not None
    assert float(comma["amount"]) == 1200
    ranged = AmountRules.parse("The term runs 2024-2025 and the fee is $25 per letter.")
    assert ranged["amount_kind"] == "Dollar amount"
    assert float(ranged["amount"]) == 25


def test_information_and_performance_are_not_form_suggestions():
    slug, reason = ClassificationSuggest.suggest("information-performance.pdf", "plain page")
    assert slug is None
    assert reason == "No suggestion"


def test_day_of_month_and_numeric_date_survive_signature_line():
    found = DateSuggest.find([{
        "page_number": 1,
        "body": "Signature: ______________\nMade this 15th day of March, 2021.\nAlso dated 04/02/2021.",
    }])
    isos = {item["iso"] for item in found}
    assert "2021-03-15" in isos
    assert "2021-04-02" in isos


def test_unflagged_file_cannot_be_excluded(admin_client, app):
    file_id = store(admin_client, "solo-agree.pdf", MadeUpFees.pdf_table())
    drain(app)
    response = admin_client.post(f"/files/{file_id}/duplicate/exclude")
    assert response.status_code == 400


def test_exclude_clears_the_flag_on_the_other_file(admin_client, app, owner_engine):
    first = store(admin_client, "Pair Agreement.pdf", MadeUpFees.pdf_table(title="Pair first"))
    second = store(admin_client, "Pair Agreement (1).pdf", MadeUpFees.pdf_table(title="Pair second"))
    drain(app)
    _client(admin_client, first, "Maple Test Co")
    _client(admin_client, second, "Maple Test Co")
    admin_client.post(f"/files/{second}/duplicate/exclude")
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{first}").data
    assert file_row(owner_engine, second)["duplicate_excluded"] is True


def test_attach_and_parent_client_change_refresh_duplicate_flags(admin_client, app, owner_engine):
    maple = store(admin_client, "maple-main.pdf", MadeUpFees.similar_text_pdf("Maple", "ninetyfive"))
    oak = store(admin_client, "oak-main.pdf", MadeUpFees.different_text_pdf())
    child = store(admin_client, "child-copy.pdf", MadeUpFees.similar_text_pdf("Child", "ninetyfive"))
    drain(app)
    _client(admin_client, maple, "Maple Test Co")
    _client(admin_client, oak, "Oak Test LLC")
    admin_client.post(f"/files/{maple}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{oak}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{child}/classification", data={"classification": "agreement"})
    _client(admin_client, child, "Maple Test Co")
    assert b"Possible duplicate of" in admin_client.get(f"/files/{child}").data
    admin_client.post(f"/files/{child}/attach", data={"main_id": str(oak), "role": "fee_schedule"})
    assert b"Possible duplicate of" not in admin_client.get(f"/files/{child}").data
    # Give the oak client the maple name by assigning the existing maple client id.
    with owner_engine.connect() as conn:
        maple_id = conn.execute(text("SELECT id FROM clients WHERE name='Maple Test Co'")).scalar()
    admin_client.post(f"/files/{oak}/client", data={"client_id": str(maple_id)})
    assert b"Possible duplicate of" in admin_client.get(f"/files/{child}").data
    assert b"Possible duplicate of" in admin_client.get(f"/files/{maple}").data


def test_forced_extract_error_logs_no_fee_text(admin_client, app, owner_engine, caplog, monkeypatch):
    file_id = extract_agreement(admin_client, app, "log-secret.pdf", MadeUpFees.pdf_table(
        [("UniqueMadeUpFeeName999", "$19.99", "Per letter")]))
    assert fees_for(owner_engine, file_id)

    def boom(*_args, **_kwargs):
        raise RuntimeError("UniqueMadeUpFeeName999 19.99")

    monkeypatch.setattr("feebench.extract.FeeFinder.find", boom)
    from feebench.processing import ExtractExisting
    with owner_engine.begin() as conn:
        conn.execute(text("UPDATE stored_files SET processing_status='Read' WHERE id=:id"), {"id": file_id})
    with caplog.at_level(logging.DEBUG):
        ExtractExisting.run(app)
    assert "UniqueMadeUpFeeName999" not in caplog.text
    assert "19.99" not in caplog.text


def test_table_row_confidence_is_high_or_medium(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "confidence-table.pdf", MadeUpFees.pdf_table())
    found = fees_for(owner_engine, file_id)
    assert found
    assert all(row["confidence_label"] in ("High", "Medium") for row in found)
    assert any(row["confidence_label"] == "High" for row in found)
    bare = extract_agreement(admin_client, app, "confidence-no-unit.xlsx", MadeUpFees.xlsx_numeric_amount())
    rows = [row for row in fees_for(owner_engine, bare) if "numeric levy" in row["name_as_written"].casefold()]
    assert rows
    assert rows[0]["confidence_label"] == "Medium"


def test_spreadsheet_rows_are_not_duplicated(admin_client, app, owner_engine):
    from openpyxl import Workbook
    import io
    book = Workbook()
    sheet = book.active
    sheet.title = "Fees"
    sheet.append(["Fee", "Amount", "Unit"])
    sheet.append(["Copies", "$0.15", "Per page"])
    sheet.append(["Scans", "$0.25", "Per page"])
    sheet.append(["Notices", "$0.40", "Per notice"])
    buf = io.BytesIO()
    book.save(buf)
    file_id = extract_agreement(admin_client, app, "three-rows.xlsx", buf.getvalue())
    found = fees_for(owner_engine, file_id)
    assert len(found) == 3
    assert all(row["source_cell_range"] for row in found)


def test_whole_number_spreadsheet_amount_stays_dollars(admin_client, app, owner_engine):
    from openpyxl import Workbook
    import io
    book = Workbook()
    sheet = book.active
    sheet.title = "Fees"
    sheet.append(["Fee", "Amount", "Unit"])
    sheet.append(["Copies", 25, "Per page"])
    buf = io.BytesIO()
    book.save(buf)
    file_id = extract_agreement(admin_client, app, "whole.xlsx", buf.getvalue())
    row = fees_for(owner_engine, file_id)[0]
    assert row["amount_kind"] == "Dollar amount"
    assert float(row["amount"]) == 25


def test_later_text_table_group_is_kept(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "two-groups.pdf", MadeUpFees.pdf_sentences([
        "Office services", "Fee Amount Unit", "Copies $0.15 Per page",
        "Additional services", "Scans $0.25 Per page",
    ]))
    names = [row["name_as_written"] for row in fees_for(owner_engine, file_id)]
    assert any("Copies" in name for name in names)
    assert any("Scans" in name for name in names)


def test_list_lines_stay_separate_fees(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "fee-list.pdf", MadeUpFees.pdf_sentences([
        "Copies $0.15 per page",
        "Scans $0.25 per page",
        "Notices $0.40 per notice",
    ]))
    found = fees_for(owner_engine, file_id)
    amounts = sorted(float(row["amount"]) for row in found if row["amount"] is not None)
    assert amounts == [0.15, 0.25, 0.40]


def test_underscored_filename_gets_a_suggestion(admin_client, app, owner_engine):
    file_id = store(admin_client, "draft_agreement.pdf", MadeUpFees.pdf_sentences([
        "Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    assert file_row(owner_engine, file_id)["suggested_classification"] == "draft"


def test_will_pay_sentence_is_not_a_high_table_fee(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "will-pay.pdf", MadeUpFees.pdf_sentences([
        "Fee Amount",
        "Copies $0.15 per page",
        "The Association will pay $500 per month for landscaping.",
    ]))
    found = fees_for(owner_engine, file_id)
    table = [row for row in found if "will pay" in (row["source_text"] or "").casefold()
             or (row["amount"] is not None and float(row["amount"]) == 500)]
    assert table
    assert all(row["confidence_label"] != "High" for row in table)


def test_tier_table_keeps_fee_name_and_billing_method(admin_client, app, owner_engine):
    file_id = extract_agreement(admin_client, app, "named-tiers.docx", MadeUpFees.docx_tier_table())
    fee = [row for row in fees_for(owner_engine, file_id) if row["amount_kind"] == "Percentage" or row.get("tier_label") is not None or True]
    named = [row for row in fees_for(owner_engine, file_id) if "coordination" in row["name_as_written"].casefold() or "project" in row["name_as_written"].casefold()]
    assert named
    assert named[0]["unit_basis_id"] is not None
