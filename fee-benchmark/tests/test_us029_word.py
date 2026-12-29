"""CLI-US-029: Read .docx and .doc files."""
from sqlalchemy import text

from madeup_docs import MadeUpDocs
from readhelp import drain, file_row, pages, store


def _tables(owner_engine, file_id):
    with owner_engine.connect() as conn:
        return [dict(r._mapping) for r in conn.execute(
            text("SELECT * FROM file_tables WHERE file_id=:id ORDER BY table_index"), {"id": file_id})]


def test_tc_029_1_docx_table_keeps_4_rows_and_3_columns(admin_client, app, owner_engine):
    file_id = store(admin_client, "table.docx", MadeUpDocs.docx_table())
    drain(app)
    tables = _tables(owner_engine, file_id)
    assert tables
    grid = tables[0]["grid"]
    assert len(grid) == 4 and all(len(row) == 3 for row in grid)
    assert grid[0] == ["Fee", "Amount", "Unit"]
    assert grid[1][0] == "Management fee"


def test_tc_029_2_docx_pdf_copy_exists_and_page_numbers_match(admin_client, app, owner_engine):
    file_id = store(admin_client, "pages.docx", MadeUpDocs.docx_plain())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["pdf_copy_key"]
    path = admin_client.application.extensions["feebench_storage"] / "objects" / row["pdf_copy_key"]
    assert path.exists() and path.read_bytes().startswith(b"%PDF")
    saved = pages(owner_engine, file_id)
    assert saved and saved[0]["page_number"] == 1


def test_tc_029_3_legacy_doc_matches_docx_text_and_table(admin_client, app, owner_engine):
    docx = MadeUpDocs.office_from_html("docx")
    doc_bytes = MadeUpDocs.office_from_html("doc")
    docx_id = store(admin_client, "table.docx", docx)
    drain(app)
    doc_id = store(admin_client, "table.doc", doc_bytes)
    drain(app)
    assert _tables(owner_engine, docx_id)[0]["grid"] == _tables(owner_engine, doc_id)[0]["grid"]
    assert pages(owner_engine, docx_id)[0]["body"]
    assert pages(owner_engine, doc_id)[0]["body"]


def test_tc_029_4_tracked_changes_are_read_without_deleted_text(admin_client, app, owner_engine):
    file_id = store(admin_client, "tracked.docx", MadeUpDocs.docx_tracked())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read"
    assert row["contains_tracked_changes"] is True
    body = " ".join(page["body"] for page in pages(owner_engine, file_id))
    assert "Inserted made-up fee line" in body
    assert "Deleted made-up fee line" not in body
    assert b"Contains tracked changes" in admin_client.get(f"/files/{file_id}").data


def test_tc_029_5_password_protected_docx_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "locked.docx", MadeUpDocs.encrypted_office())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["failure_reason"] == "Password protected"


def test_tc_029_6_corrupt_doc_fails(admin_client, app, owner_engine):
    file_id = store(admin_client, "broken.doc", MadeUpDocs.corrupt_doc())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Failed"
    assert row["failure_reason"] == "Corrupt file"


def test_three_page_docx_keeps_each_page_and_the_page_one_table(admin_client, app, owner_engine):
    file_id = store(admin_client, "three.docx", MadeUpDocs.docx_three_pages())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert [row["page_number"] for row in saved] == [1, 2, 3]
    assert "page one heading" in saved[0]["body"]
    assert "Scan fee" in saved[0]["body"]
    assert "ALPHA-TWO" not in saved[0]["body"]
    assert "ALPHA-THREE" not in saved[0]["body"]
    assert "ALPHA-TWO" in saved[1]["body"]
    assert "ALPHA-THREE" not in saved[1]["body"]
    assert "ALPHA-THREE" in saved[2]["body"]
    assert "page one heading" not in saved[2]["body"]


def test_two_page_docx_drops_a_deletion_on_page_two(admin_client, app, owner_engine):
    file_id = store(admin_client, "tracked-two.docx", MadeUpDocs.docx_tracked_two_pages())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read"
    assert row["contains_tracked_changes"] is True
    saved = pages(owner_engine, file_id)
    assert len(saved) == 2
    joined = " ".join(page["body"] for page in saved)
    assert "Second page accepted made-up fee line" in saved[1]["body"]
    assert "Deleted page two made-up fee line" not in joined
    assert b"Contains tracked changes" in admin_client.get(f"/files/{file_id}").data


def _xml_doc(body: str) -> bytes:
    return MadeUpDocs.docx_xml(
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{body}</w:body></w:document>"
    )


def test_deleting_the_does_not_cut_either(admin_client, app, owner_engine):
    blob = _xml_doc(
        "<w:p><w:r><w:t>Either option stays in the accepted sentence.</w:t></w:r>"
        "<w:del w:id='1' w:author='Tester' w:date='2026-01-01T00:00:00Z'>"
        "<w:r><w:delText>the</w:delText></w:r></w:del></w:p>"
    )
    file_id = store(admin_client, "either.docx", blob)
    drain(app)
    body = " ".join(page["body"] for page in pages(owner_engine, file_id))
    assert "Either option stays" in body
    assert "Eir" not in body.replace("Either", "")


def test_deleting_one_30_leaves_the_other_amounts(admin_client, app, owner_engine):
    blob = _xml_doc(
        "<w:p><w:r><w:t>Fee 30 and later fee 30 stay accepted.</w:t></w:r>"
        "<w:del w:id='1' w:author='Tester' w:date='2026-01-01T00:00:00Z'>"
        "<w:r><w:delText>30</w:delText></w:r></w:del>"
        "<w:r><w:t> Extra accepted 30 remains.</w:t></w:r></w:p>"
    )
    file_id = store(admin_client, "thirty.docx", blob)
    drain(app)
    body = " ".join(page["body"] for page in pages(owner_engine, file_id))
    assert body.count("30") >= 2


def test_week_replaced_by_weekday_keeps_the_insertion(admin_client, app, owner_engine):
    blob = _xml_doc(
        "<w:p><w:r><w:t>Meet next </w:t></w:r>"
        "<w:del w:id='1' w:author='Tester' w:date='2026-01-01T00:00:00Z'>"
        "<w:r><w:delText>week</w:delText></w:r></w:del>"
        "<w:ins w:id='2' w:author='Tester' w:date='2026-01-01T00:00:00Z'>"
        "<w:r><w:t>weekday</w:t></w:r></w:ins>"
        "<w:r><w:t> for the made-up board.</w:t></w:r></w:p>"
    )
    file_id = store(admin_client, "weekday.docx", blob)
    drain(app)
    body = " ".join(page["body"] for page in pages(owner_engine, file_id))
    assert "weekday" in body
    assert "week for" not in body


def test_deletion_inside_a_table_cell_is_omitted(admin_client, app, owner_engine):
    blob = _xml_doc(
        "<w:tbl><w:tr><w:tc><w:p>"
        "<w:r><w:t>Accepted cell fee</w:t></w:r>"
        "<w:del w:id='1' w:author='Tester' w:date='2026-01-01T00:00:00Z'>"
        "<w:r><w:delText> deleted cell words</w:delText></w:r></w:del>"
        "</w:p></w:tc></w:tr></w:tbl>"
        "<w:p><w:r><w:t>After the table the accepted sentence continues.</w:t></w:r></w:p>"
    )
    file_id = store(admin_client, "cell-del.docx", blob)
    drain(app)
    tables = _tables(owner_engine, file_id)
    joined = " ".join(page["body"] for page in pages(owner_engine, file_id))
    grid = " ".join(cell for row in tables[0]["grid"] for cell in row) if tables else ""
    assert "Accepted cell fee" in (joined + " " + grid)
    assert "deleted cell words" not in joined
    assert "deleted cell words" not in grid


def test_cover_break_then_natural_pages_do_not_pile_up(admin_client, app, owner_engine):
    paragraphs = [
        "Cover page unique marker COVER-ONLY for the made-up agreement.",
        "Natural page unique marker FLOW-ONE with enough letters to read clearly.",
        "Natural page unique marker FLOW-TWO with enough letters to read clearly.",
        "Natural page unique marker FLOW-THREE with enough letters to read clearly.",
        "Natural page unique marker FLOW-FOUR with enough letters to read clearly.",
    ]
    # A short cover, then a manual break, then paragraphs long enough to flow.
    flowing = (
        "FLOW-START " + ("Made-up flowing sentence for pagination. " * 220) + " FLOW-END"
    )
    file_id = store(admin_client, "cover-flow.docx",
                    MadeUpDocs.docx_flow([paragraphs[0], flowing], breaks_before={1}))
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 4
    assert "COVER-ONLY" in saved[0]["body"]
    assert "FLOW-START" not in saved[0]["body"]
    later = " ".join(page["body"] for page in saved[1:])
    assert "FLOW-START" in later and "FLOW-END" in later
    assert all(page["body"].strip() for page in saved)
    assert sum(1 for page in saved[1:] if "Made-up flowing sentence" in page["body"]) >= 3


def test_mixed_manual_and_natural_breaks_keep_page_text(admin_client, app, owner_engine):
    paragraphs = [
        "Manual start unique marker MIX-COVER with enough letters here.",
        ("MIX-FLOW ") + ("Made-up flowing sentence for pagination. " * 45),
        "MIX-END unique marker after the flowing pages with enough letters.",
    ]
    file_id = store(admin_client, "mixed-flow.docx", MadeUpDocs.docx_flow(paragraphs, breaks_before={1, 2}))
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 3
    assert "MIX-COVER" in saved[0]["body"]
    joined = [" ".join(page["body"].split()) for page in saved]
    assert any("MIX-FLOW" in body for body in joined)
    assert any("MIX-END" in body for body in joined)
    assert all(page["body"].strip() for page in saved)


def test_four_page_docx_keeps_each_marker_on_its_own_page(admin_client, app, owner_engine):
    paragraphs = [
        f"Four page unique marker PAGE-{number} with enough letters to read."
        for number in range(1, 5)
    ]
    file_id = store(admin_client, "four.docx", MadeUpDocs.docx_flow(paragraphs, breaks_before={1, 2, 3}))
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) == 4
    for index, page in enumerate(saved, start=1):
        assert f"PAGE-{index}" in page["body"]
        for other in range(1, 5):
            if other != index:
                assert f"PAGE-{other}" not in page["body"]


def test_image_only_word_page_keeps_its_ocr_text(admin_client, app, owner_engine):
    file_id = store(admin_client, "word-image.docx", MadeUpDocs.docx_with_image_page())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 2
    image_pages = [page for page in saved if page["ocr_applied"]]
    assert image_pages
    assert image_pages[0]["body"].strip()
    assert "cover text" in saved[0]["body"].casefold()


def test_word_keeps_a_trailing_symbol_on_its_own_page(admin_client, app, owner_engine):
    file_id = store(admin_client, "stars.docx", MadeUpDocs.docx_trailing_stars())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 2
    assert "***" in saved[0]["body"]
    assert "***" not in saved[1]["body"]
    assert "Second page starts" in saved[1]["body"]


def test_word_keeps_a_leading_section_mark_on_its_own_page(admin_client, app, owner_engine):
    file_id = store(admin_client, "section.docx", MadeUpDocs.docx_leading_section())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 2
    assert saved[0]["body"].lstrip().startswith("§")
    assert saved[1]["body"].lstrip().startswith("§")
    assert "§" not in saved[0]["body"].split("letters.")[-1]


def test_word_page_keeps_punctuation_unicode_and_paragraph_breaks(admin_client, app, owner_engine):
    file_id = store(admin_client, "punct.docx", MadeUpDocs.docx_punctuation())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) >= 2
    first = saved[0]["body"]
    assert "$1,250.00" in first
    assert "Owner's" in first
    assert "(see schedule A & B)" in first
    assert "—" in first
    assert "café" in first
    assert "Second paragraph keeps its own break" in first
    assert "\n" in first
    assert "PAGE-TWO" in saved[1]["body"]
    assert "PAGE-TWO" not in first


def test_tc_029_7_signed_in_users_can_open_word_text_and_anonymous_gets_401(admin_client, reviewer_client, app):
    file_id = store(admin_client, "open.docx", MadeUpDocs.docx_plain())
    drain(app)
    assert admin_client.get(f"/files/{file_id}/text").status_code == 200
    assert reviewer_client.get(f"/files/{file_id}/text").status_code == 200
    assert app.test_client().get(f"/files/{file_id}/text").status_code == 401
