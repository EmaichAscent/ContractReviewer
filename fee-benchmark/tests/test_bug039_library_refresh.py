"""BUG-039: an upload on /library refreshes the file list and the count.

The browser script replaces #library-count and #library-rows from a fresh GET of
the current library URL. These tests check that payload, and library_refresh_harness.mjs
runs the real upload script for drag-and-drop, the file picker, and a mixed batch.
"""
import shutil
import subprocess
from pathlib import Path

from conftest import docx_bytes, pdf_bytes, post_files


def _links(html):
    import re
    return re.findall(rb'class="file-link"[^>]*>([^<]+)', html)


def test_bug039_library_page_marks_the_regions_the_upload_script_refreshes(admin_client):
    page = admin_client.get("/library")
    body = page.data
    assert body.index(b'id="library-count"') < body.index(b'id="match-count"')
    assert body.index(b'id="match-count"') < body.index(b'id="bulk-classify"')
    assert body.index(b'id="bulk-classify"') < body.index(b'id="library-rows"')
    assert body.index(b'id="library-rows"') < body.index(b"No files yet. Upload files to begin.")
    assert b'<span id="match-count">0</span> files</p>' in body
    assert b'<script src="' in body and b"upload.js" in body
    assert b"<script>" not in body and b"onclick=" not in body
    assert page.headers["Referrer-Policy"] == "same-origin"
    policy = page.headers["Content-Security-Policy"]
    assert "script-src 'self'" in policy and "unsafe-inline" not in policy

    removed = admin_client.get("/library?status=removed")
    assert removed.data.index(b'id="library-count"') < removed.data.index(b'id="library-rows"')
    assert removed.data.index(b'id="library-rows"') < removed.data.index(b"No files match.")
    assert b'id="bulk-classify"' not in removed.data


def test_bug039_stored_uploads_show_up_in_the_listing_the_client_fetches(admin_client):
    assert b'<span id="match-count">0</span> files</p>' in admin_client.get("/library").data
    one = post_files(admin_client, [("made-up-one.pdf", pdf_bytes(b"bug039-one"))], api=True)
    assert one.status_code == 200 and one.get_json()["outcome"] == "stored"
    page = admin_client.get("/library").data
    assert b'<span id="match-count">1</span> file</p>' in page
    assert _links(page) == [b"made-up-one.pdf"]
    rows = page.split(b'id="library-rows"', 1)[1]
    assert b"made-up-one.pdf" in rows

    two = post_files(admin_client, [("made-up-two.docx", docx_bytes(b"bug039-two"))], api=True)
    assert two.get_json()["outcome"] == "stored"
    page = admin_client.get("/library").data
    assert b'<span id="match-count">2</span> files</p>' in page
    assert _links(page) == [b"made-up-two.docx", b"made-up-one.pdf"]


def test_bug039_mixed_batch_refreshes_stored_files_once_and_keeps_refusals_out(admin_client):
    blob = pdf_bytes(b"bug039-mixed")
    kept = post_files(admin_client, [("kept.pdf", blob)], api=True).get_json()
    refused = post_files(admin_client, [("notes.png", b"\x89PNG\r\n\x1a\nfake")], api=True).get_json()
    duplicate = post_files(admin_client, [("copy.pdf", blob)], api=True).get_json()
    other = post_files(admin_client, [("other.pdf", pdf_bytes(b"bug039-other"))], api=True).get_json()
    assert kept["outcome"] == "stored" and kept["name"] == "kept.pdf"
    assert refused["outcome"] == "refused"
    assert refused["message"] == "File type not supported. Use PDF, .docx, .doc or .xlsx"
    assert duplicate["outcome"] == "refused"
    assert duplicate["duplicate_of_name"] == "kept.pdf"
    assert duplicate["duplicate_of_url"].startswith("/files/")
    assert "Duplicate of kept.pdf, uploaded" in duplicate["message"]
    assert other["outcome"] == "stored"

    page = admin_client.get("/library").data
    assert _links(page) == [b"other.pdf", b"kept.pdf"]
    assert page.count(b">kept.pdf<") == 1
    assert b"notes.png" not in page and b"copy.pdf" not in page
    assert b'<span id="match-count">2</span> files</p>' in page

    filtered = admin_client.get("/library?q=other").data
    assert _links(filtered) == [b"other.pdf"]
    assert b'<span id="match-count">1</span> file</p>' in filtered
    assert b"kept.pdf" not in filtered


def test_bug039_upload_script_refreshes_drop_and_picker_without_reload():
    node = shutil.which("node")
    assert node, "node is required to run fee-benchmark/tests/library_refresh_harness.mjs"
    harness = Path(__file__).with_name("library_refresh_harness.mjs")
    completed = subprocess.run([node, str(harness)], capture_output=True, text=True, check=False)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    script = Path(__file__).parents[1].joinpath("feebench/static/upload.js").read_text(encoding="utf-8")
    assert "library-count" in script and "library-rows" in script
    assert "location.reload" not in script
    assert "localStorage" not in script and "sessionStorage" not in script
