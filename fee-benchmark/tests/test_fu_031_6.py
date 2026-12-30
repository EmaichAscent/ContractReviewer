"""CLI-US-FU-031-6: Handwriting flag follow-up on the original 1A pages."""
import socket

from handwriting_pages import PRINTED_WORDS, HandwritingPages
from madeup_docs import MadeUpDocs
from readhelp import drain, pages, store


def _body(owner_engine, file_id):
    return pages(owner_engine, file_id)[0]


def test_tc_fu_031_6_1_missed_right_margin_pages_are_low_quality(admin_client, app, owner_engine):
    fixtures = {
        "margin.pdf": HandwritingPages.margin_original(),
        "margin4.pdf": HandwritingPages.margin_close(),
    }
    for name, pdf in fixtures.items():
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert _body(owner_engine, file_id)["low_quality"] is True, name


def test_tc_fu_031_6_2_other_handwriting_pages_stay_low_quality(admin_client, app, owner_engine):
    items = HandwritingPages.other_handwriting()
    checked = 0
    for name, pdf in items.items():
        file_id = store(admin_client, name, pdf)
        drain(app)
        for page in pages(owner_engine, file_id):
            assert page["low_quality"] is True, (name, page["page_number"], page["body"])
            checked += 1
    assert checked == 8


def test_tc_fu_031_6_3_false_flag_clean_pages_are_normal(admin_client, app, owner_engine):
    fixtures = {
        "faint-page-7.pdf": HandwritingPages.faint_page7(),
        "logo.pdf": HandwritingPages.logo(),
    }
    for name, pdf in fixtures.items():
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert _body(owner_engine, file_id)["low_quality"] is False, name


def test_tc_fu_031_6_4_other_clean_pages_stay_normal(admin_client, app, owner_engine):
    items = HandwritingPages.other_clean()
    assert len(items) == 7
    for name, pdf in items.items():
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert _body(owner_engine, file_id)["low_quality"] is False, (name, _body(owner_engine, file_id)["body"])


def _raw_ocr_tokens(pdf_bytes, page_index=0):
    import pytesseract
    from feebench.reading import OcrEngine
    from pdf2image import convert_from_bytes

    image = convert_from_bytes(pdf_bytes, dpi=200)[page_index]
    upright, _rotation = OcrEngine._upright(image)
    data = pytesseract.image_to_data(upright, lang="eng", output_type=pytesseract.Output.DICT)
    return [token.strip() for token in data.get("text", []) if token and token.strip()]


def test_tc_fu_031_6_5_printed_words_are_kept(admin_client, app, owner_engine):
    fixtures = {
        "margin.pdf": HandwritingPages.margin_original(),
        "margin4.pdf": HandwritingPages.margin_close(),
        "faint-page-7.pdf": HandwritingPages.faint_page7(),
        "logo.pdf": HandwritingPages.logo(),
        "ffx_amounts.pdf": HandwritingPages.amounts_column(),
        "wide-amounts.pdf": HandwritingPages.wide_amount_schedule(),
    }
    fixtures.update(HandwritingPages.other_handwriting())
    fixtures.update(HandwritingPages.other_clean())
    fixtures["degraded.pdf"] = MadeUpDocs.degraded_print_pdf()
    fixtures["smudged.pdf"] = MadeUpDocs.smudged_print_pdf()
    fixtures["blur.pdf"] = MadeUpDocs.blurred_print_pdf(1.2)
    for name, pdf in fixtures.items():
        file_id = store(admin_client, f"keep-{name}", pdf)
        drain(app)
        saved_pages = pages(owner_engine, file_id)
        assert saved_pages, name
        for index, page in enumerate(saved_pages):
            body = page["body"]
            saved = body.split()
            if name in ("degraded.pdf", "smudged.pdf", "blur.pdf"):
                for token in _raw_ocr_tokens(pdf, index):
                    assert token in saved, (name, page["page_number"], token, body)
                continue
            if name == "marginrepo.pdf":
                assert body.strip(), name
                continue
            expected = PRINTED_WORDS
            if name in ("hand2.pdf", "hand3.pdf", "sig.pdf"):
                expected = ("board", "directors", "quarter", "community", "notices", "owner")
            if name == "ffx_amounts.pdf":
                for amount in ("$20.00", "$25.00", "$30.00", "$35.00"):
                    assert amount in body, (name, amount, body)
            if name == "wide-amounts.pdf":
                for amount in ("$20.50", "$25.50", "$30.50", "$35.50", "$40.50", "$45.50"):
                    assert amount in body, (name, amount, body)
            if name == "ff_section.pdf":
                assert "3.2" in body, body
            missing = [word for word in expected if word not in body.casefold()]
            if name not in ("ffx_amounts.pdf", "wide-amounts.pdf"):
                assert missing == [], (name, missing, body)


def test_tc_fu_031_6_6_degraded_printed_scans_stay_low_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "degraded-fu.pdf", MadeUpDocs.degraded_print_pdf())
    drain(app)
    assert _body(owner_engine, file_id)["low_quality"] is True


def test_tc_fu_031_6_7_ocr_makes_no_outside_network_calls(admin_client, app, owner_engine, monkeypatch):
    real_connect = socket.socket.connect

    def guarded(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("network call during OCR")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    file_id = store(admin_client, "local-fu.pdf", HandwritingPages.margin_original())
    drain(app)
    assert pages(owner_engine, file_id)


def test_tc_fu_031_6_8_original_margin_notes_hold_back_separated_handwriting(admin_client, app, owner_engine):
    file_id = store(admin_client, "hold-back-original.pdf", HandwritingPages.margin_original())
    drain(app)
    page = _body(owner_engine, file_id)
    body = page["body"].casefold()
    for word in PRINTED_WORDS:
        assert word in body, word
    for phrase in ("too expensive", "ask treasurer", "remove clause"):
        assert phrase not in body
    for word in ("expensive", "clause", "creasurer", "remove"):
        assert word not in body
    assert page["low_quality"] is True
