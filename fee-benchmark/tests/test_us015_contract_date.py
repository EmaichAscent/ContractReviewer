"""CLI-US-015: record the contract date."""
from datetime import datetime
from zoneinfo import ZoneInfo

from conftest import audit_rows, pdf_bytes, post_files

ET = ZoneInfo("America/New_York")


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    return file_id


def test_tc_015_1_a_full_effective_date_shows_as_a_month_day_and_year(admin_client):
    file_id = _agree(admin_client, "dated.pdf", b"dated")
    page = admin_client.post(f"/files/{file_id}/contract-date",
                             data={"precision": "full", "contract_date": "2021-03-15", "date_type": "effective"},
                             follow_redirects=True)
    assert b"Mar 15, 2021" in page.data


def test_tc_015_2_a_year_only_date_is_labeled_year_only(admin_client):
    file_id = _agree(admin_client, "year-only.pdf", b"year-only")
    page = admin_client.post(f"/files/{file_id}/contract-date",
                             data={"precision": "year", "contract_year": "2019", "date_type": "signing"},
                             follow_redirects=True)
    assert b"2019" in page.data
    assert b"Year only" in page.data


def test_tc_015_3_a_date_that_is_not_real_is_refused(admin_client):
    file_id = _agree(admin_client, "bad-day.pdf", b"bad-day")
    response = admin_client.post(f"/files/{file_id}/contract-date",
                                 data={"precision": "full", "contract_date": "2026-02-31", "date_type": "effective"})
    assert response.status_code == 400
    assert b"Not a real date" in response.data
    assert b"Undated" in admin_client.get(f"/files/{file_id}").data


def test_tc_015_4_a_date_more_than_one_year_ahead_is_refused(admin_client, clock):
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ET))
    file_id = _agree(admin_client, "future.pdf", b"future")
    response = admin_client.post(f"/files/{file_id}/contract-date",
                                 data={"precision": "full", "contract_date": "2028-01-01", "date_type": "effective"})
    assert response.status_code == 400
    assert b"Date is more than 1 year in the future" in response.data


def test_tc_015_5_a_date_before_1990_is_refused(admin_client):
    file_id = _agree(admin_client, "too-old.pdf", b"too-old")
    response = admin_client.post(f"/files/{file_id}/contract-date",
                                 data={"precision": "full", "contract_date": "1980-01-01", "date_type": "other"})
    assert response.status_code == 400
    assert b"Date is before 1990" in response.data


def test_tc_015_6_changing_a_date_is_audited_with_the_old_date_the_new_date_and_the_person(
        admin_client, admin, owner_engine):
    file_id = _agree(admin_client, "audited-date.pdf", b"audited-date")
    admin_client.post(f"/files/{file_id}/contract-date",
                      data={"precision": "full", "contract_date": "2021-03-15", "date_type": "effective"})
    admin_client.post(f"/files/{file_id}/contract-date",
                      data={"precision": "full", "contract_date": "2022-06-01", "date_type": "effective"})
    row = audit_rows(owner_engine, "file.contract_date")[-1]
    assert row["user_id"] == admin["id"]
    assert row["user_email"] == admin["email"]
    assert row["old_values"]["date"] == "Mar 15, 2021"
    assert row["new_values"]["date"] == "Jun 1, 2022"


def test_tc_015_7_an_attached_file_shows_the_main_files_date(admin_client):
    main = _agree(admin_client, "date-main.pdf", b"date-main")
    child = _agree(admin_client, "date-child.pdf", b"date-child")
    admin_client.post(f"/files/{main}/contract-date",
                      data={"precision": "full", "contract_date": "2021-03-15", "date_type": "effective"})
    admin_client.post(f"/files/{child}/attach", data={"main_id": main, "role": "addendum"})
    page = admin_client.get(f"/files/{child}")
    assert b"Mar 15, 2021" in page.data
    refused = admin_client.post(f"/files/{child}/contract-date",
                                data={"precision": "full", "contract_date": "2024-01-01", "date_type": "signing"})
    assert b"An attached file uses the agreement contract date" in refused.data
    assert b"Mar 15, 2021" in admin_client.get(f"/files/{child}").data


def test_tc_015_8_a_reviewer_and_an_admin_can_each_enter_a_date(admin_client, reviewer_client):
    admin_file = _agree(admin_client, "admin-date.pdf", b"admin-date")
    reviewer_file = _agree(reviewer_client, "reviewer-date.pdf", b"reviewer-date")
    assert admin_client.post(f"/files/{admin_file}/contract-date",
                             data={"precision": "full", "contract_date": "2021-03-15",
                                   "date_type": "effective"}).status_code == 302
    assert reviewer_client.post(f"/files/{reviewer_file}/contract-date",
                                data={"precision": "year", "contract_year": "2019",
                                      "date_type": "other"}).status_code == 302
