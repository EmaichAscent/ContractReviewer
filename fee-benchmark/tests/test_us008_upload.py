"""CLI-US-008: upload PDF, .docx, .doc and .xlsx files."""
import hashlib
import time

from conftest import audit_rows, doc_bytes, docx_bytes, pdf_bytes, post_files, xlsx_bytes


def _ids(client):
    return client.get("/api/files").get_json()["files"]


def test_tc_008_1_one_pdf_is_stored_and_shows_uploaded(admin_client):
    blob = b"%PDF-1.4\n" + b"0" * (20 * 1024 * 1024)
    started = time.monotonic()
    response = post_files(admin_client, [("made-up-20mb.pdf", blob)])
    page = admin_client.get("/library")
    elapsed = time.monotonic() - started
    assert response.status_code == 302
    assert b"made-up-20mb.pdf" in page.data
    assert b"Uploaded" in page.data
    assert elapsed < 5


def test_tc_008_2_twenty_five_mixed_files_each_get_a_result_row(admin_client):
    kinds = [("pdf", pdf_bytes), ("docx", docx_bytes), ("doc", doc_bytes), ("xlsx", xlsx_bytes)]
    pairs = []
    for index in range(25):
        ext, builder = kinds[index % 4]
        pairs.append((f"made-up-{index:02d}.{ext}", builder(f"batch-{index}".encode())))
    response = post_files(admin_client, pairs)
    assert response.status_code == 200
    assert b"25 selected: 25 stored, 0 refused" in response.data
    assert response.data.count(b'data-outcome="stored"') == 25
    assert len(_ids(admin_client)) == 25


def test_tc_008_3_wrong_types_are_refused_and_the_rest_of_the_batch_is_stored(admin_client):
    pairs = [
        ("notes.png", b"\x89PNG\r\n\x1a\nfake"),
        ("bundle.zip", b"PK\x03\x04not-a-real-office-file"),
        ("slides.pptx", b"PK\x03\x04slides"),
        ("old.xls", b"\xD0\xCF\x11\xE0legacy"),
        ("kept.pdf", pdf_bytes(b"kept-in-the-batch")),
    ]
    response = post_files(admin_client, pairs)
    body = response.data
    assert b"5 selected: 1 stored, 4 refused" in body
    assert body.count(b"File type not supported. Use PDF, .docx, .doc or .xlsx") == 4
    names = [row["name"] for row in _ids(admin_client)]
    assert names == ["kept.pdf"]


def test_tc_008_4_a_file_over_50_mb_is_refused(admin_client):
    blob = b"%PDF-1.4\n" + b"0" * (50 * 1024 * 1024)
    response = post_files(admin_client, [("too-big.pdf", blob)])
    assert b"File is larger than 50 MB" in response.data
    assert _ids(admin_client) == []


def test_tc_008_5_exe_renamed_to_pdf_is_refused(admin_client):
    response = post_files(admin_client, [("renamed.pdf", b"MZ\x00\x00this-is-not-a-pdf")])
    assert b"File content does not match its type" in response.data
    assert _ids(admin_client) == []


def test_tc_008_6_an_empty_file_is_refused(admin_client):
    response = post_files(admin_client, [("empty.pdf", b"")])
    assert b"File is empty" in response.data
    assert _ids(admin_client) == []


def test_tc_008_7_stored_bytes_match_the_source_and_the_checksum_is_saved(admin_client, owner_engine):
    blob = pdf_bytes(b"checksum-source-made-up")
    assert post_files(admin_client, [("checksum.pdf", blob)]).status_code == 302
    from sqlalchemy import text
    with owner_engine.connect() as conn:
        row = conn.execute(text("SELECT sha256, storage_key FROM stored_files")).mappings().one()
    path = admin_client.application.extensions["feebench_storage"] / "objects" / row["storage_key"]
    assert path.read_bytes() == blob
    assert row["sha256"] == hashlib.sha256(blob).hexdigest()


def test_tc_008_8_a_dropped_upload_leaves_no_file_and_says_try_again(app, admin):
    from feebench.records import UploadService

    class Dropped:
        def __init__(self):
            self.sent = False

        def read(self, _n=-1):
            if not self.sent:
                self.sent = True
                return b"%PDF-1.4\npartial"
            raise ConnectionError("network dropped")

    with app.app_context():
        result = UploadService.store_one(Dropped(), "partial.pdf", admin)
    assert result["message"] == "Upload failed. Try again."
    assert result["outcome"] == "refused"
    root = app.extensions["feebench_storage"]
    assert list((root / "objects").iterdir()) == []
    assert list((root / "incoming").iterdir()) == []
    script = app.root_path + "/static/upload.js"
    assert "Upload failed. Try again." in open(script, encoding="utf-8").read()
    client = app.test_client()
    from conftest import login
    login(client, admin["email"])
    assert client.get("/api/files").get_json()["files"] == []


def test_tc_008_9_upload_requires_sign_in_and_both_roles_can_upload(app, admin_client, reviewer_client):
    anon = app.test_client()
    for path in ("/files/upload", "/api/files"):
        response = anon.post(path, data={})
        assert response.status_code == 401, path
    assert post_files(admin_client, [("admin-copy.pdf", pdf_bytes(b"admin"))]).status_code == 302
    assert post_files(reviewer_client, [("reviewer-copy.pdf", pdf_bytes(b"reviewer"))]).status_code == 302
    names = {row["name"] for row in _ids(admin_client)}
    assert names == {"admin-copy.pdf", "reviewer-copy.pdf"}


def test_tc_008_10_detail_shows_name_size_uploader_and_time_and_an_audit_entry(admin_client, admin, owner_engine):
    blob = pdf_bytes(b"detail-audit")
    assert post_files(admin_client, [("original-name.pdf", blob)]).status_code == 302
    file_id = _ids(admin_client)[0]["id"]
    page = admin_client.get(f"/files/{file_id}")
    assert page.status_code == 200
    assert b"original-name.pdf" in page.data
    assert str(len(blob)).encode() + b" bytes" in page.data
    assert admin["email"].encode() in page.data
    assert b" ET" in page.data
    assert b"Uploaded" in page.data
    rows = audit_rows(owner_engine, "file.upload")
    assert rows[-1]["user_id"] == admin["id"]
    assert rows[-1]["object_id"] == str(file_id)
