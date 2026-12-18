"""BUG-040: legacy OLE2 .doc files are stored, and non-Word files renamed to .doc are not.

OLE2 directory entries store stream names in UTF-16LE. The directory sector is
reached through the FAT (and, past 109 FAT sectors, the DIFAT), so the
WordDocument name is not an ASCII marker in the first few kilobytes.
"""
import hashlib
import struct
import time

from conftest import docx_bytes, pdf_bytes, post_files, xlsx_bytes
from feebench.filekind import FileKind
from ole_sample import ENDOFCHAIN, FREESECT, SIGNATURE, STORAGE, OleSample

MAX_BYTES = 50 * 1024 * 1024
WORD_UTF16 = "WordDocument".encode("utf-16le")


def _verdict(tmp_path, name, blob):
    path = tmp_path / name
    path.write_bytes(blob)
    return FileKind.problem(name, path, len(blob), MAX_BYTES)


def _name_offset(blob: bytes) -> int:
    return blob.find(WORD_UTF16)


def test_valid_doc_uses_a_utf16_directory_name_not_the_ascii_marker(tmp_path):
    blob = OleSample.doc(b"made-up-agreement")
    assert b"WordDocument" not in blob
    assert _name_offset(blob) > 512
    assert _verdict(tmp_path, "Agreement.DOC", blob) is None


def test_worddocument_directory_entry_past_the_first_sectors_is_accepted(tmp_path):
    directory_at = 40
    blob = OleSample.doc(b"late-directory", directory_at=directory_at)
    offset = _name_offset(blob)
    # Sector index 40 starts after the header sector: (40 + 1) * 512, plus the
    # 128-byte root entry that precedes the WordDocument stream.
    assert offset == (directory_at + 1) * 512 + 128
    assert offset > 8 * 1024
    assert _verdict(tmp_path, "late.doc", blob) is None


def test_worddocument_in_a_later_directory_sector_is_accepted(tmp_path):
    directory_at = 24
    streams = [
        ("CompObj", b"comp"),
        ("1Table", b"table"),
        ("\x05SummaryInformation", b"summary"),
        ("WordDocument", b"body-past-first-directory-sector"),
    ]
    blob = OleSample.build(streams, directory_at=directory_at)
    # Four entries fill the first 512-byte directory sector. WordDocument is
    # the first entry of the next sector in the FAT chain.
    assert _name_offset(blob) == (directory_at + 2) * 512
    assert _name_offset(blob) > 8 * 1024
    assert _verdict(tmp_path, "chained.doc", blob) is None


def test_directory_reached_only_through_the_difat_is_accepted(tmp_path):
    directory_at = 13952
    blob = OleSample.doc(b"difat-directory", directory_at=directory_at)
    num_fat, = struct.unpack_from("<I", blob, 44)
    first_difat, = struct.unpack_from("<I", blob, 68)
    assert num_fat > 109
    assert first_difat != ENDOFCHAIN
    offset = _name_offset(blob)
    assert offset == (directory_at + 1) * 512 + 128
    assert offset > 1024 * 1024
    assert _verdict(tmp_path, "large.doc", blob) is None

    broken = bytearray(blob)
    # The 110th FAT sector is the only one that covers this directory index.
    # Dropping it from the DIFAT leaves the WordDocument bytes in the file
    # but no longer on a readable directory chain.
    struct.pack_into("<I", broken, (first_difat + 1) * 512, FREESECT)
    assert WORD_UTF16 in broken
    assert _verdict(tmp_path, "broken-difat.doc", bytes(broken)) == FileKind.MSG_CONTENT


def test_version4_doc_with_a_late_directory_is_accepted(tmp_path):
    directory_at = 3
    blob = OleSample.doc(b"sector-4096", directory_at=directory_at, sector_size=4096)
    assert _name_offset(blob) == (directory_at + 1) * 4096 + 128
    assert _name_offset(blob) > 8 * 1024
    assert _verdict(tmp_path, "wide.doc", blob) is None


def test_ascii_worddocument_marker_is_not_a_doc(tmp_path):
    blob = SIGNATURE + b"\x00" * 64 + b"WordDocument" + b"made-up"
    assert b"WordDocument" in blob
    assert _verdict(tmp_path, "ascii.doc", blob) == FileKind.MSG_CONTENT


def test_plain_text_exe_and_png_renamed_to_doc_are_rejected(tmp_path):
    samples = {
        "notes.doc": b"Quarterly fee schedule, not a Word file\n",
        "program.doc": b"MZ\x90\x00this-is-not-a-word-file",
        "picture.doc": b"\x89PNG\r\n\x1a\nnot-a-word-file",
    }
    for name, blob in samples.items():
        assert _verdict(tmp_path, name, blob) == FileKind.MSG_CONTENT, name


def test_other_ole_types_renamed_to_doc_are_rejected(tmp_path):
    samples = {
        "sheet.doc": OleSample.xls(b"fees"),
        "sheet-biff5.doc": OleSample.xls(b"fees", stream="Book"),
        "slides.doc": OleSample.ppt(b"slides"),
    }
    for name, blob in samples.items():
        assert WORD_UTF16 not in blob
        assert _verdict(tmp_path, name, blob) == FileKind.MSG_CONTENT, name


def test_worddocument_bytes_inside_a_non_word_stream_are_rejected(tmp_path):
    payload = b"cell-value" + WORD_UTF16 + b"WordDocument"
    blob = OleSample.xls(payload)
    assert WORD_UTF16 in blob
    assert b"WordDocument" in blob
    assert _verdict(tmp_path, "decoy.doc", blob) == FileKind.MSG_CONTENT


def test_worddocument_bytes_in_a_directory_name_padding_are_rejected(tmp_path):
    blob = bytearray(OleSample.build([("Data", b"x")]))
    marker = "Data".encode("utf-16le") + b"\x00\x00"
    start = blob.find(marker)
    assert start != -1
    blob[start + len(marker):start + len(marker) + len(WORD_UTF16)] = WORD_UTF16
    assert WORD_UTF16 in blob
    assert _verdict(tmp_path, "padded.doc", bytes(blob)) == FileKind.MSG_CONTENT


def test_an_unlinked_worddocument_directory_slot_is_rejected(tmp_path):
    # Root and Workbook occupy the first two slots. The next slot stays
    # unlinked, so the name is on disk without being a stream of this file.
    blob = OleSample.with_unlinked_stream(OleSample.xls(b"sheet"), "WordDocument")
    assert WORD_UTF16 in blob
    assert _verdict(tmp_path, "unlinked.doc", blob) == FileKind.MSG_CONTENT


def test_lookalike_stream_names_and_a_storage_are_rejected(tmp_path):
    lookalikes = [
        OleSample.build([("WordDocumentBackup", b"nope")]),
        OleSample.build([("MyWordDocument", b"nope")]),
        OleSample.build([("WordDocument", b"storage")], kinds={"WordDocument": STORAGE}),
    ]
    for blob in lookalikes:
        assert _verdict(tmp_path, "lookalike.doc", blob) == FileKind.MSG_CONTENT


def test_a_cyclic_directory_chain_is_rejected_without_hanging(tmp_path):
    blob = bytearray(OleSample.doc(b"cycle"))
    fat_sector, = struct.unpack_from("<I", blob, 76)
    directory, = struct.unpack_from("<I", blob, 48)
    struct.pack_into("<I", blob, (fat_sector + 1) * 512 + directory * 4, directory)
    started = time.monotonic()
    assert _verdict(tmp_path, "cycle.doc", bytes(blob)) == FileKind.MSG_CONTENT
    assert time.monotonic() - started < 1


def test_pdf_docx_and_xlsx_checks_are_unchanged(tmp_path):
    accepted = {
        "scan.pdf": pdf_bytes(b"scanned-pages"),
        "agreement.docx": docx_bytes(b"word"),
        "fees.xlsx": xlsx_bytes(b"sheet"),
    }
    for name, blob in accepted.items():
        assert _verdict(tmp_path, name, blob) is None, name
    assert _verdict(tmp_path, "scan.pdf", b"MZ not a pdf") == FileKind.MSG_CONTENT
    assert _verdict(tmp_path, "fees.xlsx", OleSample.xls()) == FileKind.MSG_CONTENT


def test_api_and_library_upload_store_a_doc_whose_directory_is_not_at_the_start(admin_client, owner_engine):
    blob = OleSample.doc(b"api-late-directory", directory_at=40)
    assert _name_offset(blob) > 8 * 1024
    response = post_files(admin_client, [("made-up-agreement.doc", blob)], api=True)
    body = response.get_json()
    assert response.status_code == 200
    assert body["outcome"] == "stored"
    assert body["message"] == "Stored"
    assert body["name"] == "made-up-agreement.doc"
    listed = admin_client.get("/api/files").get_json()["files"]
    assert [row["name"] for row in listed] == ["made-up-agreement.doc"]
    assert b"made-up-agreement.doc" in admin_client.get("/library").data

    from sqlalchemy import text
    with owner_engine.connect() as conn:
        row = conn.execute(text("SELECT sha256, storage_key FROM stored_files")).mappings().one()
    stored = admin_client.application.extensions["feebench_storage"] / "objects" / row["storage_key"]
    assert stored.read_bytes() == blob
    assert row["sha256"] == hashlib.sha256(blob).hexdigest()

    form = OleSample.doc(b"library-form", directory_at=30)
    uploaded = post_files(admin_client, [("library-upload.doc", form)])
    assert uploaded.status_code == 302
    page = admin_client.get("/library")
    assert b"library-upload.doc" in page.data
    assert b"Uploaded" in page.data


def test_api_and_library_upload_reject_spoofed_doc_files(admin_client):
    rejected = [
        ("notes.doc", b"this is plain text, not a Word document"),
        ("program.doc", b"MZ\x90\x00not-a-word-file"),
        ("picture.doc", b"\x89PNG\r\n\x1a\nnot-a-word-file"),
        ("sheet.doc", OleSample.xls(b"Workbook-table")),
        ("legacy-sheet.doc", OleSample.xls(b"biff5", stream="Book")),
        ("slides.doc", OleSample.ppt(b"deck")),
        ("decoy.doc", OleSample.xls(b"prefix" + WORD_UTF16 + b"WordDocument")),
    ]
    for name, blob in rejected:
        response = post_files(admin_client, [(name, blob)], api=True)
        body = response.get_json()
        assert body["outcome"] == "refused", name
        assert body["message"] == "File content does not match its type", name
        assert body["file_id"] is None
    assert admin_client.get("/api/files").get_json()["files"] == []

    page = post_files(admin_client, [("notes-form.doc", b"still plain text")])
    assert b"File content does not match its type" in page.data
    assert admin_client.get("/api/files").get_json()["files"] == []


def test_api_still_stores_pdf_docx_and_xlsx(admin_client):
    pairs = [
        ("scanned-agreement.pdf", pdf_bytes(b"scan-pages")),
        ("made-up.docx", docx_bytes(b"docx-body")),
        ("made-up.xlsx", xlsx_bytes(b"xlsx-body")),
    ]
    for name, blob in pairs:
        body = post_files(admin_client, [(name, blob)], api=True).get_json()
        assert body["outcome"] == "stored", name
        assert body["message"] == "Stored"
    names = {row["name"] for row in admin_client.get("/api/files").get_json()["files"]}
    assert names == {"scanned-agreement.pdf", "made-up.docx", "made-up.xlsx"}
