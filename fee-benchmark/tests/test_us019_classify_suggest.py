"""CLI-US-019: Suggest a classification from the file name and first page."""
from conftest import audit_rows
from madeup_fees import MadeUpFees
from readhelp import drain, file_row, store


WORDS = (
    ("scorecard", "Scorecard"),
    ("template", "Template"),
    ("sample", "Sample"),
    ("draft", "Draft"),
    ("proposal", "Proposal"),
    ("redline", "Draft"),
    ("form", "Form"),
)


def test_tc_019_1_file_name_words_produce_suggestions(admin_client, app, owner_engine):
    for word, label in WORDS:
        file_id = store(admin_client, f"made-up-{word}-file.pdf", MadeUpFees.pdf_sentences(
            ["Maple Harbor Community Association made-up page with enough letters."]))
        drain(app)
        page = admin_client.get(f"/files/{file_id}")
        assert f"Suggested: {label}".encode() in page.data
        assert word.encode() in page.data
        assert b"File name contains" in page.data


def test_tc_019_2_management_agreement_and_signature_suggest_agreement(admin_client, app):
    file_id = store(admin_client, "plain-name.pdf", MadeUpFees.first_page_agreement())
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"Suggested: Agreement" in page.data


def test_tc_019_3_no_rule_shows_no_suggestion(admin_client, app):
    file_id = store(admin_client, "plain-notes.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    page = admin_client.get(f"/files/{file_id}")
    assert b"No suggestion" in page.data


def test_tc_019_4_accept_saves_classification_and_suggestion_alone_does_not(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-template-file.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    assert file_row(owner_engine, file_id)["classification"] == "unclassified"
    assert admin_client.post(f"/files/{file_id}/suggestion/classification").status_code == 302
    assert file_row(owner_engine, file_id)["classification"] == "template"
    assert audit_rows(owner_engine, "file.suggest_classify_accept")


def test_tc_019_5_twenty_made_up_files_match_at_least_80_percent(admin_client, app, owner_engine):
    samples = []
    for index in range(12):
        samples.append((f"agree-{index}.pdf", MadeUpFees.first_page_agreement(), "agreement"))
    for word, slug in (("template", "template"), ("sample", "sample"), ("scorecard", "scorecard"),
                       ("draft", "draft"), ("proposal", "proposal"), ("form", "form"),
                       ("template-two", "template"), ("sample-two", "sample")):
        name = f"made-up-{word}.pdf"
        samples.append((name, MadeUpFees.pdf_sentences(
            ["Maple Harbor Community Association made-up page with enough letters."]), slug))
    hits = 0
    for name, data, expected in samples:
        file_id = store(admin_client, name, data)
        drain(app)
        admin_client.post(f"/files/{file_id}/classification", data={"classification": expected})
        suggested = file_row(owner_engine, file_id)["suggested_classification"]
        if suggested == expected:
            hits += 1
    assert len(samples) == 20
    assert hits >= 16


def test_tc_019_6_reviewer_and_admin_can_accept_suggestions(admin_client, reviewer_client, app, owner_engine):
    first = store(admin_client, "made-up-template-one.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    second = store(admin_client, "made-up-template-two.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    assert reviewer_client.post(f"/files/{first}/suggestion/classification").status_code == 302
    assert admin_client.post(f"/files/{second}/suggestion/classification").status_code == 302
    assert file_row(owner_engine, first)["classification"] == "template"
    assert file_row(owner_engine, second)["classification"] == "template"


def test_tc_019_7_staff_classification_is_not_replaced_by_suggestion(admin_client, app, owner_engine):
    file_id = store(admin_client, "made-up-template-keep.pdf", MadeUpFees.pdf_sentences(
        ["Maple Harbor Community Association made-up page with enough letters."]))
    drain(app)
    admin_client.post(f"/files/{file_id}/classification", data={"classification": "sample"})
    page = admin_client.get(f"/files/{file_id}")
    assert file_row(owner_engine, file_id)["classification"] == "sample"
    assert b"Sample" in page.data
