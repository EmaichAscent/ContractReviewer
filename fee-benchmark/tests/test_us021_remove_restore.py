"""CLI-US-021: an admin removes and restores a file.

TC-021-5 (removed files drop out of the counted-fees page) is deferred to
Release 1C. That page is CLI-US-046. Removed files are already left out of the
library and out of duplicate checks. TC-021-4 is the regression that a restore
with no active copy of the same bytes still succeeds. TC-021-7 refuses a
restore when an active file already has that checksum.
"""
import re

from conftest import audit_rows, pdf_bytes, post_files
from feebench.records import CountingRules


def _agree(client, name, token):
    assert post_files(client, [(name, pdf_bytes(token))]).status_code == 302
    file_id = client.get("/api/files").get_json()["files"][0]["id"]
    client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    return file_id


def test_tc_021_1_remove_with_a_reason_hides_the_file_and_audits_the_reason(admin_client, admin, owner_engine):
    file_id = _agree(admin_client, "wrong-upload.pdf", b"wrong-upload")
    response = admin_client.post(f"/files/{file_id}/remove", data={"reason": "Uploaded the wrong made-up file"})
    assert response.status_code == 200
    assert admin_client.get("/api/files").get_json()["files"] == []
    assert b"wrong-upload.pdf" not in admin_client.get("/library").data
    row = audit_rows(owner_engine, "file.remove")[-1]
    assert row["user_id"] == admin["id"]
    assert row["details"]["reason"] == "Uploaded the wrong made-up file"
    assert not CountingRules.counts_as_agreement({"removed_at": "set", "attached_to": None,
                                                 "classification": "agreement"})


def test_tc_021_2_remove_without_a_reason_is_refused(admin_client):
    file_id = _agree(admin_client, "needs-a-reason.pdf", b"needs-a-reason")
    response = admin_client.post(f"/files/{file_id}/remove", data={"reason": "   "})
    assert response.status_code == 400
    assert b"Enter a reason" in response.data
    assert len(admin_client.get("/api/files").get_json()["files"]) == 1


def test_tc_021_3_removing_a_main_file_confirms_and_removes_its_attachments(admin_client):
    main = _agree(admin_client, "remove-main.pdf", b"remove-main")
    first = _agree(admin_client, "remove-exhibit.pdf", b"remove-exhibit")
    second = _agree(admin_client, "remove-addendum.pdf", b"remove-addendum")
    admin_client.post(f"/files/{first}/attach", data={"main_id": main, "role": "exhibit"})
    admin_client.post(f"/files/{second}/attach", data={"main_id": main, "role": "addendum"})
    warning = admin_client.post(f"/files/{main}/remove", data={"reason": "Wrong made-up package"})
    assert b"remove-exhibit.pdf" in warning.data
    assert b"remove-addendum.pdf" in warning.data
    assert len(admin_client.get("/api/files").get_json()["files"]) == 3
    admin_client.post(f"/files/{main}/remove", data={"reason": "Wrong made-up package", "confirm": "yes"})
    assert admin_client.get("/api/files").get_json()["files"] == []


def test_tc_021_4_restore_with_no_active_match_brings_the_file_back_with_its_tags_and_date(admin_client):
    file_id = _agree(admin_client, "restore-me.pdf", b"restore-me")
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "agreement"})
    admin_client.post(f"/files/{file_id}/client", data={"new_name": "Restore Test Co", "new_city": "Austin",
                                                       "new_state": "TX"})
    admin_client.post(f"/files/{file_id}/contract-date",
                      data={"precision": "full", "contract_date": "2021-03-15", "date_type": "effective"})
    admin_client.post(f"/files/{file_id}/remove", data={"reason": "Made-up, put it back"})
    removed = admin_client.get("/library?status=removed")
    assert b"restore-me.pdf" in removed.data
    assert b"Restore" in removed.data
    admin_client.post(f"/files/{file_id}/restore")
    page = admin_client.get(f"/files/{file_id}").data
    assert b"Uploaded" in page
    assert b"Agreement" in page
    assert b"Restore Test Co" in page
    assert b'class="city-value">Austin<' in page
    assert b'class="state-value">TX<' in page
    assert b"Mar 15, 2021" in page
    assert [row["name"] for row in admin_client.get("/api/files").get_json()["files"]] == ["restore-me.pdf"]


def test_tc_021_7_restore_is_refused_when_an_active_file_has_the_same_checksum(admin_client, admin, owner_engine):
    blob = pdf_bytes(b"restore-after-reupload")
    assert post_files(admin_client, [("file-a.pdf", blob)]).status_code == 302
    removed = admin_client.get("/api/files").get_json()["files"][0]
    assert admin_client.post(f"/files/{removed['id']}/remove", data={"reason": "Made-up removal before reupload"}).status_code == 200
    assert post_files(admin_client, [("file-b.pdf", blob)]).status_code == 302
    active = admin_client.get("/api/files").get_json()["files"]
    assert [row["name"] for row in active] == ["file-b.pdf"]
    refused = admin_client.post(f"/files/{removed['id']}/restore")
    assert refused.status_code == 400
    assert b"This file is already in the library as file-b.pdf. Restore cancelled." in refused.data
    assert [row["name"] for row in admin_client.get("/api/files").get_json()["files"]] == ["file-b.pdf"]
    from sqlalchemy import text
    with owner_engine.connect() as conn:
        still_removed = conn.execute(text("SELECT removed_at IS NOT NULL FROM stored_files WHERE id=:id"),
                                     {"id": removed["id"]}).scalar()
    assert still_removed is True
    entry = audit_rows(owner_engine, "file.duplicate_refused")[-1]
    assert entry["user_id"] == admin["id"]
    assert entry["object_id"] == str(active[0]["id"])
    assert entry["details"]["matched_file_name"] == "file-b.pdf"
    assert entry["details"]["matched_file_id"] == active[0]["id"]
    assert entry["details"]["sha256"]


def test_tc_021_6_a_reviewer_cannot_remove_a_file(reviewer_client, admin_client):
    file_id = _agree(admin_client, "reviewer-cannot-remove.pdf", b"reviewer-cannot-remove")
    response = reviewer_client.post(f"/files/{file_id}/remove", data={"reason": "Trying anyway"})
    assert response.status_code == 403
    assert len(admin_client.get("/api/files").get_json()["files"]) == 1
    library = re.search(rb'data-file-id="%d"' % file_id, admin_client.get("/library").data)
    assert library
