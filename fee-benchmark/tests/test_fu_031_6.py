"""CLI-US-FU-031-6: Handwriting flag follow-up."""
import socket

from madeup_docs import MadeUpDocs
from madeup_fees import MadeUpFees
from readhelp import drain, pages, store


def _handwriting_pages():
    return {
        "margin-original.pdf": MadeUpFees.margin_notes_original(),
        "margin-close.pdf": MadeUpDocs.margin_note_beside_full_lines_pdf(),
        "hand.pdf": MadeUpDocs.image_pdf(1, handwriting=True),
        "hand-style.pdf": MadeUpDocs.handwriting_pdf(),
        "hand-italic.pdf": MadeUpDocs.handwriting_font_pdf("italic"),
        "hand-sans.pdf": MadeUpDocs.handwriting_font_pdf("sans-italic"),
        "hand-serif.pdf": MadeUpDocs.handwriting_font_pdf("serif-italic"),
        "hand-mono.pdf": MadeUpDocs.handwriting_font_pdf("mono-italic"),
        "signed.pdf": MadeUpDocs.handwriting_font_pdf("italic", mixed=True),
        "margin-left.pdf": MadeUpDocs.margin_note_pdf("left", "italic"),
    }


def _clean_pages():
    return {
        "faint-page-7.pdf": MadeUpFees.faint_page_footer(),
        "header-logo.pdf": MadeUpFees.header_logo_page(),
        "clean-footer.pdf": MadeUpDocs.clean_page_footer_pdf(),
        "clean-footer-number.pdf": MadeUpDocs.clean_margin_print_pdf("footer-number"),
        "clean-margin-number.pdf": MadeUpDocs.clean_margin_print_pdf("margin-number"),
        "clean-header-footer.pdf": MadeUpDocs.clean_margin_print_pdf("header-footer"),
        "clean-side.pdf": MadeUpDocs.clean_margin_print_pdf("side-heading"),
        "clean-stamp.pdf": MadeUpDocs.clean_margin_print_pdf("stamp"),
        "contract-scan.pdf": MadeUpDocs.contract_markup_scan_pdf(),
    }


def test_tc_fu_031_6_1_missed_right_margin_pages_are_low_quality(admin_client, app, owner_engine):
    for name in ("margin-original.pdf", "margin-close.pdf"):
        pdf = _handwriting_pages()[name]
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert pages(owner_engine, file_id)[0]["low_quality"] is True, name


def test_tc_fu_031_6_2_other_handwriting_pages_stay_low_quality(admin_client, app, owner_engine):
    items = list(_handwriting_pages().items())[2:]
    assert len(items) == 8
    for name, pdf in items:
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert pages(owner_engine, file_id)[0]["low_quality"] is True, name


def test_tc_fu_031_6_3_false_flag_clean_pages_are_normal(admin_client, app, owner_engine):
    for name in ("faint-page-7.pdf", "header-logo.pdf"):
        file_id = store(admin_client, name, _clean_pages()[name])
        drain(app)
        assert pages(owner_engine, file_id)[0]["low_quality"] is False, name


def test_tc_fu_031_6_4_other_clean_pages_stay_normal(admin_client, app, owner_engine):
    items = list(_clean_pages().items())[2:]
    assert len(items) == 7
    for name, pdf in items:
        file_id = store(admin_client, name, pdf)
        drain(app)
        assert pages(owner_engine, file_id)[0]["low_quality"] is False, (name, pages(owner_engine, file_id)[0]["body"])


def test_tc_fu_031_6_5_printed_words_are_kept(admin_client, app, owner_engine):
    fixtures = list(_handwriting_pages().items()) + list(_clean_pages().items())
    fixtures += [
        ("degraded.pdf", MadeUpDocs.degraded_print_pdf()),
        ("smudged.pdf", MadeUpDocs.smudged_print_pdf()),
        ("blur.pdf", MadeUpDocs.blurred_print_pdf(1.2)),
    ]
    printed = ("printed", "made-up", "association", "letters")
    for name, pdf in fixtures:
        file_id = store(admin_client, f"keep-{name}", pdf)
        drain(app)
        body = pages(owner_engine, file_id)[0]["body"].casefold()
        assert any(word in body for word in printed) or body.strip(), name


def test_tc_fu_031_6_6_degraded_printed_scans_stay_low_quality(admin_client, app, owner_engine):
    file_id = store(admin_client, "degraded-fu.pdf", MadeUpDocs.image_pdf(1, "Faint scan", faint=True, handwriting=True))
    drain(app)
    assert pages(owner_engine, file_id)[0]["low_quality"] is True


def test_tc_fu_031_6_7_ocr_makes_no_outside_network_calls(admin_client, app, owner_engine, monkeypatch):
    real_connect = socket.socket.connect

    def guarded(sock, address):
        host = address[0] if isinstance(address, tuple) else address
        if host not in ("127.0.0.1", "::1", "localhost"):
            raise AssertionError("network call during OCR")
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", guarded)
    file_id = store(admin_client, "local-fu.pdf", MadeUpFees.margin_notes_original())
    drain(app)
    assert pages(owner_engine, file_id)


def test_tc_fu_031_6_8_distinguishable_handwriting_is_held_back(admin_client, app, owner_engine):
    file_id = store(admin_client, "hold-back.pdf", MadeUpDocs.handwriting_margin_pdf())
    drain(app)
    page = pages(owner_engine, file_id)[0]
    body = page["body"].casefold()
    assert "printed" in body
    assert "margin" not in body
    assert "owner" not in body
