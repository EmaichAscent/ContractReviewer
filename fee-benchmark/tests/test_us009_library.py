"""CLI-US-009: library list, search, filters, detail and download."""
import hashlib
import re

from conftest import audit_rows, pdf_bytes, post_files


def _store(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    return client.get("/api/files").get_json()["files"][0]["id"]


def test_tc_009_1_first_50_of_135_files_newest_first(admin_client):
    for index in range(1, 136):
        assert post_files(admin_client, [(f"made-up-{index:03d}.pdf", pdf_bytes(f"n{index}".encode()))]).status_code == 302
    started = __import__("time").monotonic()
    page = admin_client.get("/library")
    elapsed = __import__("time").monotonic() - started
    assert elapsed < 2
    assert b"File name" in page.data and b"Classification" in page.data
    assert b"Client tag" in page.data and b"State" in page.data and b"City" in page.data
    assert b"Contract date" in page.data and b"Older-than-5-years flag" in page.data and b"Status" in page.data
    links = re.findall(rb'class="file-link"[^>]*>([^<]+)', page.data)
    assert len(links) == 50
    assert links[0] == b"made-up-135.pdf"
    assert b"made-up-086.pdf" in links
    assert b"made-up-085.pdf" not in links
    assert b'id="match-count">135<' in page.data
    assert b"Next" in page.data


def test_tc_009_2_search_matches_file_name_without_case(admin_client):
    _store(admin_client, "Northwind-Test.pdf", b"north")
    _store(admin_client, "unrelated-made-up.pdf", b"other")
    def names(html):
        return re.findall(rb'class="file-link"[^>]*>([^<]+)', html)

    page = admin_client.get("/library?q=northwind")
    assert names(page.data) == [b"Northwind-Test.pdf"]
    assert b'id="match-count">1<' in page.data
    page = admin_client.get("/library?q=NORTHWIND-test")
    assert names(page.data) == [b"Northwind-Test.pdf"]


def test_tc_009_3_filters_for_classification_status_state_and_age_flag(admin_client, clock):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    clock.freeze(datetime(2026, 12, 1, 12, 0, tzinfo=ZoneInfo("America/New_York")))
    kept = _store(admin_client, "filter-keep.pdf", b"keep")
    other = _store(admin_client, "filter-other.pdf", b"other")
    removed = _store(admin_client, "filter-removed.pdf", b"removed")
    admin_client.post(f"/files/{kept}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{other}/classification", data={"classification": "template"})
    admin_client.post(f"/files/{kept}/client", data={"new_name": "Filter Test Co", "new_city": "Austin", "new_state": "TX"})
    admin_client.post(f"/files/{kept}/contract-date", data={"precision": "full", "contract_date": "2020-01-15",
                                                           "date_type": "effective"})
    admin_client.post(f"/files/{removed}/remove", data={"reason": "Made-up filter removal"})

    classified = admin_client.get("/library?classification=agreement")
    assert b"filter-keep.pdf" in classified.data and b"filter-other.pdf" not in classified.data
    assert b'id="match-count">1<' in classified.data

    state = admin_client.get("/library?state=TX")
    assert b"filter-keep.pdf" in state.data and b"filter-other.pdf" not in state.data

    older = admin_client.get("/library?older=older")
    assert b"filter-keep.pdf" in older.data and b"filter-other.pdf" not in older.data

    gone = admin_client.get("/library?status=removed")
    assert b"filter-removed.pdf" in gone.data and b"filter-keep.pdf" not in gone.data
    assert b'id="match-count">1<' in gone.data


def test_tc_009_4_detail_shows_the_row_fields_the_package_and_download(admin_client):
    file_id = _store(admin_client, "detail-row.pdf", b"detail-row")
    page = admin_client.get(f"/files/{file_id}")
    assert page.status_code == 200
    assert b"detail-row.pdf" in page.data
    assert b"Unclassified" in page.data
    assert b"Undated" in page.data
    assert b"Date unknown" in page.data
    assert b"Uploaded" in page.data
    assert b"Package" in page.data
    assert b"Download original" in page.data


def test_tc_009_5_download_matches_the_stored_checksum_and_is_audited(admin_client, admin, owner_engine):
    blob = pdf_bytes(b"download-checksum")
    file_id = _store(admin_client, "download-me.pdf", b"download-checksum")
    downloaded = admin_client.get(f"/files/{file_id}/download")
    assert hashlib.sha256(downloaded.data).hexdigest() == hashlib.sha256(blob).hexdigest()
    rows = audit_rows(owner_engine, "file.download")
    assert rows[-1]["user_id"] == admin["id"]
    assert rows[-1]["object_id"] == str(file_id)
    assert "download" in rows[-1]["action"]


def test_tc_009_6_empty_library_invites_an_upload(admin_client):
    page = admin_client.get("/library")
    assert b"No files yet. Upload files to begin." in page.data
    assert b">Upload<" in page.data


def test_tc_009_7_a_missing_file_is_404(admin_client):
    response = admin_client.get("/files/99999")
    assert response.status_code == 404
    assert b"File not found" in response.data


def test_tc_009_8_download_without_a_session_is_401(app, admin_client):
    file_id = _store(admin_client, "private.pdf", b"private-bytes")
    response = app.test_client().get(f"/files/{file_id}/download")
    assert response.status_code == 401
    assert b"private-bytes" not in response.data
