"""CLI-US-016: undated agreements.

TC-016-5 (review complete warns "This agreement has no date") is deferred to
Release 1C. Review complete is CLI-US-047 and is not in this release.
"""
import os
import re
from datetime import datetime

from conftest import pdf_bytes, post_files
from sqlalchemy import text


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    return file_id


def test_tc_016_1_a_package_with_no_contract_date_is_labeled_undated(admin_client):
    file_id = _agree(admin_client, "undated.pdf", b"undated")
    page = admin_client.get("/library").data
    row_start = page.find(b'data-file-id="%d"' % file_id)
    row = page[row_start:page.find(b"</tr>", row_start)]
    assert b"Undated" in row


def test_tc_016_2_the_file_last_modified_date_is_not_used_as_the_contract_date(admin_client, owner_engine):
    file_id = _agree(admin_client, "mtime.pdf", b"mtime")
    with owner_engine.connect() as conn:
        key = conn.execute(text("SELECT storage_key FROM stored_files WHERE id=:id"), {"id": file_id}).scalar()
        year = conn.execute(text("SELECT contract_year FROM stored_files WHERE id=:id"), {"id": file_id}).scalar()
    assert year is None
    path = admin_client.application.extensions["feebench_storage"] / "objects" / key
    stamp = datetime(2020, 6, 1).timestamp()
    os.utime(path, (stamp, stamp))
    page = admin_client.get(f"/files/{file_id}").data
    assert b"Undated" in page
    assert b"2020" not in page.split(b'class="contract"')[1].split(b"</dd>")[0]


def test_tc_016_3_the_needs_date_filter_shows_only_undated_packages(admin_client):
    undated = _agree(admin_client, "needs-date.pdf", b"needs-date")
    dated = _agree(admin_client, "has-date.pdf", b"has-date")
    admin_client.post(f"/files/{dated}/contract-date",
                      data={"precision": "full", "contract_date": "2021-03-15", "date_type": "effective"})
    page = admin_client.get("/library?needs_date=1")
    names = re.findall(rb'class="file-link"[^>]*>([^<]+)', page.data)
    assert names == [b"needs-date.pdf"]
    assert b'id="match-count">1<' in page.data
    assert undated


def test_tc_016_4_an_undated_package_shows_date_unknown_in_the_age_column(admin_client):
    file_id = _agree(admin_client, "unknown-age.pdf", b"unknown-age")
    page = admin_client.get(f"/files/{file_id}").data
    age = page.split(b'class="age">', 1)[1].split(b"</dd>", 1)[0].strip()
    assert age == b"Date unknown"
    assert age not in (b"Yes", b"No")
    assert b"Older than 5 years" not in age


def test_tc_016_6_adding_a_date_removes_the_undated_label_and_calculates_the_flag(admin_client, clock):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ZoneInfo("America/New_York")))
    file_id = _agree(admin_client, "now-dated.pdf", b"now-dated")
    page = admin_client.post(f"/files/{file_id}/contract-date",
                             data={"precision": "full", "contract_date": "2020-01-01", "date_type": "effective"},
                             follow_redirects=True)
    contract = page.data.split(b'class="contract">', 1)[1].split(b"</dd>", 1)[0]
    age = page.data.split(b'class="age">', 1)[1].split(b"</dd>", 1)[0]
    assert b"Undated" not in contract
    assert b"Jan 1, 2020" in contract
    assert b"Older than 5 years" in age


def test_tc_016_7_a_reviewer_and_an_admin_can_see_the_undated_label_and_filter(admin_client, reviewer_client):
    _agree(reviewer_client, "shared-undated.pdf", b"shared-undated")
    for client in (admin_client, reviewer_client):
        page = client.get("/library?needs_date=1")
        assert page.status_code == 200
        assert b"Undated" in page.data
        assert b"shared-undated.pdf" in page.data


def test_tc_016_8_there_is_no_action_that_sets_the_contract_date_from_the_upload_date(admin_client):
    file_id = _agree(admin_client, "no-bulk-upload-date.pdf", b"no-bulk-upload-date")
    assert admin_client.post("/files/contract-dates/from-upload", data={"file_id": file_id}).status_code == 404
    assert admin_client.post("/api/files/contract-date-from-upload", data={"file_id": file_id}).status_code == 404
    assert b"Undated" in admin_client.get(f"/files/{file_id}").data
