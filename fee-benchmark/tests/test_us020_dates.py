"""CLI-US-020: Suggest contract date from the text."""
from sqlalchemy import text

from conftest import audit_rows
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


def test_tc_020_1_effective_date_is_suggested_with_page_and_words(admin_client, app):
    file_id = store(admin_client, "dated.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Suggested: 2021-03-15, Effective date, page 1" in page.data
    assert b"March 15, 2021" in page.data


def test_tc_020_2_blank_placeholders_are_not_dates(admin_client, app):
    file_id = store(admin_client, "blank-date.pdf", MadeUpFees.dated_pdf("this ___ day of _______, 20__"))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Suggested:" not in page.data or b"202" not in page.data.split(b"Date suggestion")[-1][:200]


def test_tc_020_3_address_does_not_suggest_location(admin_client, app):
    file_id = store(admin_client, "address.pdf", MadeUpFees.dated_pdf("Austin, TX 78701"))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Austin" not in page.data or b"Suggested:" not in page.data
    assert b"city suggestion" not in page.data.lower()


def test_tc_020_4_accept_saves_date_and_ignore_leaves_date(admin_client, app, owner_engine):
    first = store(admin_client, "accept-date.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    second = store(admin_client, "ignore-date.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    drain(app)
    admin_client.post(f"/files/{first}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{second}/classification", data={"classification": "agreement"})
    assert admin_client.post(f"/files/{first}/suggestion/date", data={"iso": "2021-03-15"}).status_code == 302
    assert str(file_row(owner_engine, first)["contract_date"]) == "2021-03-15"
    assert audit_rows(owner_engine, "file.suggest_date_accept")
    before = file_row(owner_engine, second)["contract_date"]
    assert admin_client.post(f"/files/{second}/suggestion/date/ignore").status_code == 302
    assert file_row(owner_engine, second)["contract_date"] == before
    assert b"Suggested: 2021-03-15" not in admin_client.get(f"/files/{second}").data


def test_tc_020_5_two_dates_are_listed_and_none_applied(admin_client, app, owner_engine):
    file_id = store(admin_client, "two-dates.pdf", MadeUpFees.pdf_sentences([
        "effective as of March 15, 2021",
        "signed on April 2, 2021",
        "Maple Harbor Community Association made-up agreement.",
    ]))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"2021-03-15" in page.data
    assert b"2021-04-02" in page.data
    assert file_row(owner_engine, file_id)["contract_date"] is None


def test_tc_020_6_reviewer_and_admin_can_accept_date_suggestions(admin_client, reviewer_client, app, owner_engine):
    first = store(admin_client, "rev-date.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    second = store(admin_client, "adm-date.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    drain(app)
    admin_client.post(f"/files/{first}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{second}/classification", data={"classification": "agreement"})
    assert reviewer_client.post(f"/files/{first}/suggestion/date", data={"iso": "2021-03-15"}).status_code == 302
    assert admin_client.post(f"/files/{second}/suggestion/date", data={"iso": "2021-03-15"}).status_code == 302
    assert str(file_row(owner_engine, first)["contract_date"]) == "2021-03-15"
    assert str(file_row(owner_engine, second)["contract_date"]) == "2021-03-15"


def test_tc_020_7_undated_package_stays_date_unknown(admin_client, app, owner_engine):
    file_id = store(admin_client, "undated.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up agreement with no calendar date."]))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    row = file_row(owner_engine, file_id)
    assert row["contract_date"] is None
    page = admin_client.get(f"/files/{file_id}")
    assert b"Date unknown" in page.data
    assert b"Suggested: 202" not in page.data


def test_tc_020_8_staff_date_is_not_replaced_by_suggestion(admin_client, app, owner_engine):
    file_id = store(admin_client, "kept-date.pdf", MadeUpFees.dated_pdf("effective as of March 15, 2021"))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{file_id}/contract-date", data={
        "precision": "full", "contract_date": "2020-01-15", "date_type": "effective"})
    with owner_engine.begin() as conn:
        conn.execute(text(
            "UPDATE stored_files SET processing_status='Uploaded', read_queued=true WHERE id=:id"), {"id": file_id})
    drain(app)
    assert str(file_row(owner_engine, file_id)["contract_date"]) == "2020-01-15"
    page = admin_client.get(f"/files/{file_id}")
    assert b"2020-01-15" in page.data or b"Jan" in page.data or b"2020" in page.data
