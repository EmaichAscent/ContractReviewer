"""CLI-US-030: Read .xlsx fee sheets."""
from sqlalchemy import text

from madeup_docs import MadeUpDocs
from readhelp import drain, file_row, store


def _sheets(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT * FROM file_sheets WHERE file_id=:id ORDER BY id"), {"id": file_id})]


def test_tc_030_1_three_sheets_with_one_hidden(admin_client, app, owner_engine):
    file_id = store(admin_client, "sheets.xlsx", MadeUpDocs.xlsx_three_sheets())
    drain(app)
    sheets = _sheets(owner_engine, file_id)
    names = {row["sheet_name"]: row for row in sheets}
    assert names["Fees"]["hidden"] is False
    assert names["Notes"]["hidden"] is False
    assert names["Secret"]["hidden"] is True
    assert names["Secret"]["grid"] is None
    row = file_row(owner_engine, file_id)
    assert "Hidden sheet not read: Secret" in row["hidden_sheet_notes"]
    text_page = admin_client.get(f"/files/{file_id}/text").data.decode()
    assert text_page.count("Hidden sheet not read: Secret") == 1
    fees = names["Fees"]["grid"]
    assert fees[3][0] == "Management fee"
    from feebench.reading import DocumentReader
    assert DocumentReader.source_ref("Fees", 4, 1, 4) == "Fees!A4:D4"


def test_tc_030_2_formula_cells_store_the_saved_cached_result(admin_client, app, owner_engine):
    file_id = store(admin_client, "formula.xlsx", MadeUpDocs.xlsx_formula())
    drain(app)
    grid = _sheets(owner_engine, file_id)[0]["grid"]
    assert grid[2][0] in (25, 25.0, "25")


def test_tc_030_3_merged_cells_keep_the_value_on_the_top_left(admin_client, app, owner_engine):
    file_id = store(admin_client, "merged.xlsx", MadeUpDocs.xlsx_merged())
    drain(app)
    sheet = _sheets(owner_engine, file_id)[0]
    assert sheet["grid"][0][0] == "Merged made-up heading"
    assert sheet["grid"][0][1] in (None, "")
    assert any("A1:C1" in item for item in (sheet["merged"] or []))


def test_tc_030_4_empty_workbook_fails_no_data_found(admin_client, app, owner_engine):
    file_id = store(admin_client, "empty.xlsx", MadeUpDocs.xlsx_empty())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["failure_reason"] == "No data found"


def test_tc_030_5_password_protected_xlsx_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "locked.xlsx", MadeUpDocs.encrypted_office())
    drain(app)
    assert file_row(owner_engine, file_id)["failure_reason"] == "Password protected"


def test_tc_030_6_sheet_table_view_shows_row_numbers(admin_client, app):
    file_id = store(admin_client, "view.xlsx", MadeUpDocs.xlsx_three_sheets())
    drain(app)
    page = admin_client.get(f"/files/{file_id}/sheets/Fees")
    assert page.status_code == 200
    assert b"Management fee" in page.data
    assert b">4<" in page.data or b">1<" in page.data


def test_tc_030_7_signed_in_users_can_open_sheets_and_anonymous_gets_401(admin_client, reviewer_client, app):
    file_id = store(admin_client, "auth.xlsx", MadeUpDocs.xlsx_three_sheets())
    drain(app)
    assert admin_client.get(f"/files/{file_id}/text").status_code == 200
    assert reviewer_client.get(f"/files/{file_id}/sheets/Fees").status_code == 200
    assert app.test_client().get(f"/files/{file_id}/sheets/Fees").status_code == 401
