"""CLI-US-010: exact duplicate detection. A duplicate counts as refused."""
import re

from conftest import audit_rows, pdf_bytes, post_files


def test_tc_010_1_same_bytes_and_a_different_name_are_refused_with_a_link(admin_client):
    blob = pdf_bytes(b"same-bytes-made-up")
    assert post_files(admin_client, [("file-a.pdf", blob)]).status_code == 302
    original = admin_client.get("/api/files").get_json()["files"][0]
    response = post_files(admin_client, [("file-a-copy.pdf", blob)])
    assert response.status_code == 200
    assert f'Duplicate of <a href="/files/{original["id"]}">file-a.pdf</a>, uploaded'.encode() in response.data
    assert len(admin_client.get("/api/files").get_json()["files"]) == 1


def test_tc_010_2_same_name_and_different_bytes_are_stored(admin_client):
    assert post_files(admin_client, [("same-name.pdf", pdf_bytes(b"first-bytes"))]).status_code == 302
    response = post_files(admin_client, [("same-name.pdf", pdf_bytes(b"second-bytes"))])
    assert response.status_code == 302
    assert b"Duplicate of" not in admin_client.get("/library").data
    names = [row["name"] for row in admin_client.get("/api/files").get_json()["files"]]
    assert names.count("same-name.pdf") == 2


def test_tc_010_3_the_second_copy_in_a_batch_is_a_duplicate_of_the_first(admin_client):
    blob = pdf_bytes(b"batch-twin")
    response = post_files(admin_client, [("first-twin.pdf", blob), ("second-twin.pdf", blob)])
    assert b"2 selected: 1 stored, 1 refused" in response.data
    assert re.search(rb'Duplicate of <a href="/files/\d+">first-twin.pdf</a>, uploaded', response.data)
    names = [row["name"] for row in admin_client.get("/api/files").get_json()["files"]]
    assert names == ["first-twin.pdf"]


def test_tc_010_4_a_removed_file_does_not_block_uploading_the_same_bytes(admin_client):
    blob = pdf_bytes(b"removed-then-uploaded")
    assert post_files(admin_client, [("removed-original.pdf", blob)]).status_code == 302
    file_id = admin_client.get("/api/files").get_json()["files"][0]["id"]
    assert admin_client.post(f"/files/{file_id}/remove", data={"reason": "Wrong made-up file"}).status_code == 200
    response = post_files(admin_client, [("removed-original-again.pdf", blob)])
    assert response.status_code == 302
    stored = admin_client.get("/api/files").get_json()["files"]
    assert [row["name"] for row in stored] == ["removed-original-again.pdf"]
    assert b"Duplicate of" not in admin_client.get("/library").data


def test_tc_010_5_a_refused_duplicate_is_in_the_audit_log(admin_client, admin, owner_engine):
    blob = pdf_bytes(b"audit-duplicate")
    assert post_files(admin_client, [("audited-original.pdf", blob)]).status_code == 302
    original = admin_client.get("/api/files").get_json()["files"][0]
    post_files(admin_client, [("audited-copy.pdf", blob)])
    row = audit_rows(owner_engine, "file.duplicate_refused")[-1]
    assert row["user_id"] == admin["id"]
    assert row["details"]["matched_file_name"] == "audited-original.pdf"
    assert row["details"]["matched_file_id"] == original["id"]
    page = admin_client.get("/admin/audit?action=file.duplicate_refused")
    assert b"duplicate refused" in page.data
    assert admin["email"].encode() in page.data


def test_tc_010_6_a_reviewer_gets_the_same_duplicate_result_as_an_admin(admin_client, reviewer_client):
    blob = pdf_bytes(b"role-duplicate")
    assert post_files(admin_client, [("role-original.pdf", blob)]).status_code == 302
    admin_result = post_files(admin_client, [("role-admin-copy.pdf", blob)])
    reviewer_result = post_files(reviewer_client, [("role-reviewer-copy.pdf", blob)])
    needle = rb'Duplicate of <a href="/files/\d+">role-original.pdf</a>, uploaded'
    assert re.search(needle, admin_result.data)
    assert re.search(needle, reviewer_result.data)
    assert len(admin_client.get("/api/files").get_json()["files"]) == 1
