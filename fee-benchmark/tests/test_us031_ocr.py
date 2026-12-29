"""CLI-US-031: OCR for image-only scanned pages."""
import socket
import time

from madeup_docs import MadeUpDocs
from readhelp import drain, file_row, pages, store


def _words(text):
    return [token.casefold() for token in (text or "").replace(".", " ").split() if token]


def test_tc_031_1_five_page_clean_scan_has_at_least_95_percent_word_match(admin_client, app, owner_engine):
    expected = "Maple Harbor scanned fee page"
    file_id = store(admin_client, "scan5.pdf", MadeUpDocs.image_pdf(5, expected))
    drain(app)
    saved = pages(owner_engine, file_id)
    assert len(saved) == 5
    wanted = _words(expected + " Sample association scan for local OCR testing. No real client information appears in this made-up page.")
    got = _words(" ".join(row["body"] for row in saved))
    hits = sum(1 for word in wanted if word in got)
    assert hits / len(wanted) >= 0.95


def test_tc_031_2_thirty_page_scan_finishes_within_10_minutes(admin_client, app, owner_engine):
    file_id = store(admin_client, "scan30.pdf", MadeUpDocs.image_pdf(30, "Thirty page scan"))
    started = time.monotonic()
    drain(app)
    assert time.monotonic() - started < 600
    assert file_row(owner_engine, file_id)["processing_status"] == "Read"
    assert len(pages(owner_engine, file_id)) == 30


def test_tc_031_3_rotated_pages_are_turned_upright_and_read(admin_client, app, owner_engine):
    for angle in (90, 180, 270):
        file_id = store(admin_client, f"rot{angle}.pdf",
                        MadeUpDocs.image_pdf(1, "Upright made-up scan", rotate=angle))
        drain(app)
        body = pages(owner_engine, file_id)[0]["body"].casefold()
        assert "upright" in body or "scan" in body


def test_tc_031_4_low_confidence_page_is_marked_low_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "faint.pdf", MadeUpDocs.image_pdf(1, "Faint scan", faint=True, handwriting=True))
    drain(app)
    saved = pages(owner_engine, file_id)
    assert saved
    page = saved[0]
    assert page["low_quality"] is True
    assert page["body"].strip()
    view = admin_client.get(f"/files/{file_id}/pages/1")
    assert b"Low-quality text" in view.data


def test_tc_031_5_whole_file_under_100_characters_fails_no_text_after_ocr(admin_client, app, owner_engine):
    file_id = store(admin_client, "blank.pdf", MadeUpDocs.blank_scan_pdf())
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["failure_reason"] == "No text found after OCR"


def test_tc_031_6_handwriting_is_absent_and_page_is_low_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "hand.pdf", MadeUpDocs.image_pdf(1, handwriting=True))
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert "handwritten" not in page["body"].casefold()
    assert page["low_quality"] is True


def test_handwriting_style_page_is_low_quality_and_drops_handwritten_words(admin_client, app, owner_engine):
    file_id = store(admin_client, "hand-style.pdf", MadeUpDocs.handwriting_pdf())
    drain(app)
    saved = pages(owner_engine, file_id)
    assert saved
    page = saved[0]
    assert page["low_quality"] is True
    body = page["body"].casefold()
    assert "handwritten" not in body
    assert "harbor" not in body
    assert "printed" in body


def test_clean_printed_fee_table_keeps_amounts_and_normal_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "fee-table.pdf", MadeUpDocs.fee_table_scan_pdf())
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is False
    body = page["body"]
    for amount in ("1,250.00", "75.50", "0.25", "5%", "300.00"):
        assert amount in body or amount.replace(",", "") in body.replace(",", "")


def test_handwriting_fonts_mark_mostly_handwritten_pages_low_quality(admin_client, app, owner_engine):
    for style in ("italic", "sans-italic", "serif-italic", "mono-italic"):
        file_id = store(admin_client, f"hand-{style}.pdf", MadeUpDocs.handwriting_font_pdf(style))
        drain(app)
        page = pages(owner_engine, file_id)[0]
        assert page["low_quality"] is True, style
        body = page["body"].casefold()
        for word in ("handwritten", "maple", "harbor", "signature", "ledger"):
            assert word not in body, (style, word, body)
        assert "printed heading" in body
        assert "printed letters" in body


def test_printed_page_with_handwritten_signature_is_low_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "signed.pdf", MadeUpDocs.handwriting_font_pdf("italic", mixed=True))
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is True
    assert "printed" in page["body"].casefold()
    assert "signature" not in page["body"].casefold()


def test_clean_contract_scan_keeps_markers_rates_and_normal_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "contract-scan.pdf", MadeUpDocs.contract_markup_scan_pdf())
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is False
    body = page["body"]
    for token in ("(a)", "1.", "8(b)", "3.2", "$1,250.00", "$2.50/unit", "$0.25/page", "5%"):
        assert token in body or token.replace("§ ", "") in body


def _raw_ocr_tokens(pdf_bytes):
    import pytesseract
    from feebench.reading import OcrEngine
    from pdf2image import convert_from_bytes

    image = convert_from_bytes(pdf_bytes, dpi=200)[0]
    upright, _rotation = OcrEngine._upright(image)
    data = pytesseract.image_to_data(upright, lang="eng", output_type=pytesseract.Output.DICT)
    return [token.strip() for token in data.get("text", []) if token and token.strip()]


def test_heavily_degraded_printed_scan_keeps_every_ocr_word(admin_client, app, owner_engine):
    pdf = MadeUpDocs.degraded_print_pdf()
    file_id = store(admin_client, "degraded.pdf", pdf)
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read", row["failure_reason"]
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is True
    saved = page["body"].split()
    for token in _raw_ocr_tokens(pdf):
        assert token in saved


def test_smudged_printed_scan_keeps_every_ocr_word(admin_client, app, owner_engine):
    pdf = MadeUpDocs.smudged_print_pdf()
    file_id = store(admin_client, "smudged.pdf", pdf)
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read", row["failure_reason"]
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is False
    saved = page["body"].split()
    for token in _raw_ocr_tokens(pdf):
        assert token in saved


def _assert_every_ocr_token_kept(admin_client, app, owner_engine, name, pdf):
    file_id = store(admin_client, name, pdf)
    drain(app)
    row = file_row(owner_engine, file_id)
    assert row["processing_status"] == "Read", row["failure_reason"]
    saved = pages(owner_engine, file_id)[0]["body"].split()
    for token in _raw_ocr_tokens(pdf):
        assert token in saved, token


def test_blurred_printed_scans_keep_every_ocr_word(admin_client, app, owner_engine):
    for radius in (0.6, 1.2, 1.8):
        _assert_every_ocr_token_kept(
            admin_client, app, owner_engine, f"blur-{radius}.pdf", MadeUpDocs.blurred_print_pdf(radius))


def test_heading_and_bold_body_keep_every_printed_token(admin_client, app, owner_engine):
    pdf = MadeUpDocs.heading_bold_pdf()
    _assert_every_ocr_token_kept(admin_client, app, owner_engine, "heading-bold.pdf", pdf)
    files = admin_client.get("/api/files").get_json()["files"]
    file_id = [row["id"] for row in files if row["name"] == "heading-bold.pdf"][0]
    body = pages(owner_engine, file_id)[0]["body"]
    assert "Fee Schedule" in body
    assert "Exhibit A" in body
    assert pages(owner_engine, file_id)[0]["low_quality"] is False


def test_evenly_degraded_printed_scans_keep_every_ocr_word(admin_client, app, owner_engine):
    levels = (
        (1.4, 0.55, (70, 70, 70)),
        (2.0, 0.45, (90, 90, 90)),
        (2.6, 0.40, (80, 80, 80)),
    )
    for index, (blur, contrast, fill) in enumerate(levels):
        _assert_every_ocr_token_kept(
            admin_client, app, owner_engine, f"even-{index}.pdf",
            MadeUpDocs.even_degraded_pdf(blur, contrast, fill))


def test_no_printed_reference_drops_nothing():
    from PIL import Image
    from feebench.reading import OcrEngine

    image = Image.new("RGB", (400, 200), "white")
    lines = {
        (1, 1, 1): [("faint", 40, (10, 10, 80, 30)), ("printed", 42, (100, 12, 90, 28)),
                    ("words", 38, (200, 11, 70, 30)), ("stay", 41, (280, 10, 50, 29))],
        (1, 1, 2): [("every", 35, (10, 60, 70, 32)), ("token", 33, (90, 62, 70, 30)),
                    ("kept", 36, (170, 61, 60, 31)), ("here", 34, (240, 60, 50, 30))],
    }
    assert OcrEngine._handwritten_lines(image, lines) == set()


def test_margin_note_pages_are_flagged_and_keep_printed_text(admin_client, app, owner_engine):
    variants = (("left", "italic"), ("right", "sans-italic"), ("left", "serif-italic"))
    printed = (
        "Printed heading on a made-up page.",
        "These printed letters stay readable.",
        "Printed board note for the file.",
        "The manager keeps every printed word.",
    )
    for index, (side, style) in enumerate(variants):
        pdf = MadeUpDocs.margin_note_pdf(side, style)
        file_id = store(admin_client, f"margin-{index}.pdf", pdf)
        drain(app)
        page = pages(owner_engine, file_id)[0]
        assert page["low_quality"] is True, (side, style, page["body"])
        body = page["body"]
        for sentence in printed:
            for word in sentence.replace(".", "").split():
                assert word.casefold() in body.casefold(), (side, style, word, body)


def test_printed_margin_marks_stay_normal_quality(admin_client, app, owner_engine):
    for kind in ("footer-number", "margin-number", "header-footer", "side-heading", "stamp"):
        pdf = MadeUpDocs.clean_margin_print_pdf(kind)
        file_id = store(admin_client, f"clean-{kind}.pdf", pdf)
        drain(app)
        page = pages(owner_engine, file_id)[0]
        assert page["low_quality"] is False, (kind, page["body"])
        assert "printed" in page["body"].casefold()


def test_handwriting_line_key_includes_paragraph_number():
    from feebench.reading import OcrEngine

    data = {"block_num": [1, 1], "par_num": [1, 2], "line_num": [1, 1]}
    first = OcrEngine._line_key(data, 0, 2)
    second = OcrEngine._line_key(data, 1, 2)
    assert first == (1, 1, 1)
    assert second == (1, 2, 1)
    assert first != second


def test_printed_page_with_handwritten_margin_notes_drops_those_words(admin_client, app, owner_engine):
    file_id = store(admin_client, "margin.pdf", MadeUpDocs.handwriting_margin_pdf())
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is True
    body = page["body"].casefold()
    assert "printed" in body
    assert "margin" not in body
    assert "owner" not in body


def test_full_width_and_header_margin_notes_are_flagged(admin_client, app, owner_engine):
    cases = (
        ("beside.pdf", MadeUpDocs.margin_note_beside_full_lines_pdf(),
         "Full width printed line 1 keeps every made-up association word."),
        ("top-note.pdf", MadeUpDocs.margin_note_header_footer_pdf("top"),
         "Printed heading on a made-up association scan page."),
        ("bottom-note.pdf", MadeUpDocs.margin_note_header_footer_pdf("bottom"),
         "The manager keeps every printed association word here."),
    )
    for name, pdf, sentence in cases:
        file_id = store(admin_client, name, pdf)
        drain(app)
        page = pages(owner_engine, file_id)[0]
        assert page["low_quality"] is True, (name, page["body"])
        for word in sentence.replace(".", "").split():
            assert word.casefold() in page["body"].casefold(), (name, word, page["body"])


def test_centered_page_footer_stays_normal(admin_client, app, owner_engine):
    file_id = store(admin_client, "page-7.pdf", MadeUpDocs.clean_page_footer_pdf())
    drain(app)
    page = pages(owner_engine, file_id)[0]
    assert page["low_quality"] is False
    assert "printed" in page["body"].casefold()


def test_rotation_fallback_turns_a_sideways_page_upright(monkeypatch):
    import pytesseract
    from feebench.reading import OcrEngine
    from madeup_docs import MadeUpDocs
    from pdf2image import convert_from_bytes

    def fail_osd(_image):
        raise RuntimeError("orientation detection failed")

    monkeypatch.setattr(pytesseract, "image_to_osd", fail_osd)
    for angle in (90, 270):
        image = convert_from_bytes(MadeUpDocs.image_pdf(1, "Upright made-up scan", rotate=angle), dpi=150)[0]
        body, _confidence, rotation, _low, _raw = OcrEngine.read_image(image)
        assert "upright" in body.casefold() or "scan" in body.casefold(), (angle, rotation, body)


def test_tc_031_7_ocr_makes_zero_outside_network_calls(admin_client, app, owner_engine, monkeypatch):
    real_connect = socket.socket.connect

    def guarded(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("network call during OCR")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    file_id = store(admin_client, "local-ocr.pdf", MadeUpDocs.image_pdf(1, "Local OCR page"))
    drain(app)
    assert file_row(owner_engine, file_id)["processing_status"] in ("Read", "Failed")
    assert pages(owner_engine, file_id)


def test_tc_031_8_signed_in_users_can_open_ocr_text_and_anonymous_gets_401(admin_client, reviewer_client, app):
    file_id = store(admin_client, "ocr-auth.pdf", MadeUpDocs.image_pdf(1, "Auth OCR page"))
    drain(app)
    assert admin_client.get(f"/files/{file_id}/text").status_code == 200
    assert reviewer_client.get(f"/files/{file_id}/pages/1").status_code == 200
    assert app.test_client().get(f"/files/{file_id}/text").status_code == 401
